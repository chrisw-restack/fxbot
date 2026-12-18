"""Screen and replay EURUSD London overlap momentum with one worker."""

from datetime import datetime
from functools import partial
from pathlib import Path
import shlex
import sys

import pandas as pd

import config
from audit_hikkake_research import HOLDOFF, OUT, schedule
from audit_strategy_research import file_hash, save_json
from research_candidates import FAMILIES
from research_hikkake_session import (RESEARCH_VERSIONS, SAMPLE, cost_assumptions, coverage_for, ledger, main)
from research_strategy_session import artifact_link, read_json
from strategies.research_london_momentum import DECISION_HOUR, LONDON, OPEN_HOUR, research_session


KEY = 'research_london_momentum_h1'
SYMBOL = 'EURUSD'
OUTPUT = OUT.parent / 'strategy_research_20261207_london'
FAMILY = FAMILIES[KEY]
NAME = FAMILY.candidate_id(SYMBOL)
WRITE_LEDGER = partial(ledger, boundary='<!-- Dec 7 London checkpoints end -->')


def london_coverage(family, symbol, cache, output):
    audit = coverage_for(family, symbol, cache, output)
    if not audit['prepared'] or 'london_windows' in audit:
        return audit
    indexes = {tf: pd.DatetimeIndex(pd.read_csv(info['path'], usecols=['time'], parse_dates=['time']).time)
               for tf, info in audit['prepared'].items()}
    begins = pd.Timestamp(audit['coverage_warmup_start_utc'])
    folds = schedule(symbol)
    days = pd.bdate_range(begins, folds[-1][-1], inclusive='left')
    missing = []
    decisions = []
    for stamp in days:
        day = stamp.date()
        if not research_session(day):
            continue
        hours = pd.DatetimeIndex([datetime.combine(day, hour, LONDON) for hour in (OPEN_HOUR, DECISION_HOUR)])
        hours = hours.tz_convert('UTC').tz_localize(None)
        due = hours[-1] + pd.Timedelta(hours=1)
        decisions.append(due)
        expected = pd.date_range(hours[0], periods=4, freq='15min').union(
            pd.date_range(hours[1], periods=5, freq='15min'))
        missing_h1, missing_m15 = hours.difference(indexes['H1']), expected.difference(indexes['M15'])
        if len(missing_h1) or len(missing_m15):
            missing.append({'decision_utc': due, 'missing_h1': missing_h1.astype(str).tolist(),
                            'missing_m15': missing_m15.astype(str).tolist(), 'exact_next_fill': due in indexes['M15']})

    def counts(first, last):
        eligible = sum(first <= day < last for day in decisions)
        incomplete = sum(first <= row['decision_utc'] < last for row in missing)
        return {'eligible': eligible, 'complete': eligible - incomplete, 'incomplete': incomplete}

    audit['london_windows'] = {
        'scope': '08:00 and 13:00 London H1 parents and their M15 children, plus 14:00 executable M15. '
                 'Rollovers and open-position gaps are handled by the full M15 audit and run exposures.',
        'excluded_sessions': 'Weekends, 1 January, and 25 December. Other holidays remain in the quote audit.',
        'incomplete_sessions': missing,
        'by_year': {year: counts(pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1))
                    for year in range(begins.year, folds[-1][-1].year)},
        'by_fold': [{'fold': ordinal, 'train': counts(train, test), 'test': counts(test, cutoff)}
                    for ordinal, (train, test, cutoff) in enumerate(folds, 1)],
    }
    save_json(output / 'coverage' / f'{NAME}.json', audit)
    return audit


def measure_costs():
    """Join exact 2015 fill times to cached FXCM quotes and measure four-hour moves."""
    sample_path = OUTPUT / 'runs' / NAME / 'sizing_sample.json'
    sample = read_json(sample_path)
    start, end = map(pd.Timestamp, SAMPLE)
    if end >= HOLDOFF:
        raise ValueError('Protected holdout closed')
    audit = read_json(OUTPUT / 'coverage' / f'{NAME}.json')
    source = Path(audit['prepared']['M15']['path'])
    if file_hash(source) != audit['prepared']['M15']['sha256']:
        raise ValueError('Prepared input hash changed')
    fills = pd.read_csv(source, parse_dates=['time']).set_index('time').loc[start:end - pd.Timedelta(minutes=15)]
    signals = [row for row in sample['independent']['signals'] if row['status'] == 'executable'
               and row['fill_delay_minutes'] == 0]
    timestamps = pd.DatetimeIndex([pd.Timestamp(row['fill_bar_open_utc']) for row in signals])
    archives = OUT / 'fxcm_quote_evidence' / 'raw'
    quote_parts, receipts = [], []
    for path in sorted(archives.glob('EURUSD_2015_*.csv.gz')):
        quote = pd.read_csv(path, usecols=['DateTime', 'BidOpen', 'AskOpen'])
        quote.index = pd.DatetimeIndex(pd.to_datetime(quote.pop('DateTime'), format='%m/%d/%Y %H:%M:%S.%f'))
        matches = quote.loc[quote.index.intersection(timestamps)]
        if matches.empty:
            continue
        quote_parts.append(matches)
        week = int(path.name.split('_')[-1].split('.')[0])
        receipts.append({'path': str(path), 'sha256': file_hash(path), 'matched_rows': len(matches),
                         'url': f'https://candledata.fxcorporate.com/m1/EURUSD/2015/{week}.csv.gz'})
    spreads = {}
    bid_diff = {}
    pip = config.PIP_SIZE[SYMBOL]
    if quote_parts:
        for stamp, matches in pd.concat(quote_parts).groupby(level=0):
            unique = matches.drop_duplicates().dropna()
            if len(unique) == 1 and unique.AskOpen.iloc[0] >= unique.BidOpen.iloc[0] > 0:
                spreads[stamp] = (unique.AskOpen.iloc[0] - unique.BidOpen.iloc[0]) / pip
                bid_diff[stamp] = abs(unique.BidOpen.iloc[0] - fills.at[stamp, 'open']) / pip
    spreads = pd.Series(spreads, dtype=float)
    p90 = round(float(spreads.quantile(.9)), 6) if len(spreads) else None
    stressed = cost_assumptions(FAMILY, SYMBOL, True, p90)
    hurdle = (stressed['spread_pips'] + 2 * stressed['slippage_pips']
              + stressed['round_trip_commission_usd_per_lot'] / config.PIP_VALUE_USD[SYMBOL])
    rows = []
    for signal, stamp in zip(signals, timestamps):
        clock = pd.date_range(stamp, periods=16, freq='15min')
        if not clock.isin(fills.index).all():
            continue
        window = fills.loc[clock]
        bid = signal['fill_bid']
        long = signal['direction'] == 'BUY'
        favorable = window.high.max() - bid if long else bid - window.low.min()
        signed_close = (window.close.iloc[-1] - bid) * (1 if long else -1)
        rows.append({'fill_utc': stamp, 'side': signal['direction'], 'gross_mfe_pips': favorable / pip,
                     'gross_endpoint_pips': signed_close / pip, 'endpoint_after_hurdle_pips': signed_close / pip - hurdle,
                     'stop_pips_at_executable_fill': abs(signal['fill_with_spread_and_slippage'] - signal['stop']) / pip,
                     'fxcm_spread_pips': spreads.get(stamp), 'fxcm_bid_diff_pips': bid_diff.get(stamp)})
    if not rows:
        raise ValueError('No complete training-only four-hour paths')
    values = pd.DataFrame(rows)
    median_mfe = float(values.gross_mfe_pips.median())
    enough = len(spreads) >= 10 and median_mfe > hurdle
    receipt = {'matched': len(spreads), 'eligible': len(signals), 'complete_paths': len(rows),
               'spread_pips': {'median': round(float(spreads.median()), 6) if len(spreads) else None, 'p90': p90},
               'median_fxcm_bid_diff_pips': float(pd.Series(bid_diff, dtype=float).median()) if bid_diff else None,
               'hurdle_pips': hurdle, 'median_gross_mfe_pips': median_mfe,
               'median_endpoint_after_hurdle_pips': float(values.endpoint_after_hurdle_pips.median()),
               'fraction_gross_mfe_exceeded_hurdle': float((values.gross_mfe_pips > hurdle).mean()),
               'median_stop_pips_at_executable_fill': float(values.stop_pips_at_executable_fill.median()),
               'passes_cost_opportunity_screen': enough, 'observations': rows}
    path = OUTPUT / 'cost_screen.json'
    save_json(path, {'source_documentation': 'https://github.com/fxcm/MarketData', 'archives': receipts,
                     'initial_training_only_utc': SAMPLE, 'sizing_path': str(sample_path), 'sizing_sha256': file_hash(sample_path),
                     'command': shlex.join([sys.executable, *sys.argv]),
                     'method': 'Exact UTC FXCM M1 opens, compared with Dukascopy bid; no feed blending. Four-hour bid MFE '
                               'ignores SL/TP and has no execution implication. Hurdle includes stressed spread, '
                               'commission and one slip each for entry and exit. Four-hour paths end before rollover.',
                     'candidates': {NAME: receipt}})
    WRITE_LEDGER(NAME, 'cost-screen', f'Training-only cost screen. {len(spreads)}/{len(signals)} exact FXCM '
                 f'matches and {len(rows)} complete four-hour paths. Median favorable move {median_mfe:.2f} pips '
                 f'and stressed hurdle {hurdle:.2f} pips. {artifact_link(path, "Quote and move evidence")}.', OUTPUT)
    print({key: value for key, value in receipt.items() if key != 'observations'})


if __name__ == '__main__':
    if sys.argv[1:] == ['--measure-costs']:
        measure_costs()
    else:
        if '--screen-only' not in sys.argv and '--help' not in sys.argv and '-h' not in sys.argv:
            evidence = read_json(OUTPUT / 'cost_screen.json')
            if not evidence['candidates'][NAME]['passes_cost_opportunity_screen']:
                raise SystemExit('Training quote and opportunity screen did not pass')
            if file_hash(Path(evidence['sizing_path'])) != evidence['sizing_sha256']:
                raise SystemExit('Saved sizing data changed after the cost screen')
        versions = (*RESEARCH_VERSIONS, 'research_london_momentum_session.py', 'strategies/research_london_momentum.py')
        main((KEY,), OUTPUT, versions, london_coverage, WRITE_LEDGER, always_stress=True)
