"""Audit the gold ADX candidate's quote coverage and reprice frozen folds."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from functools import partial
from io import StringIO
from itertools import takewhile
from pathlib import Path
import shlex
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import requests

from audit_hikkake_research import BAR_AGG, OUT, read_quotes, schedule, session_grids
from audit_strategy_research import PRICES, file_hash, save_json
from data.histdata_provenance import validate_output_metadata
from research_adx_session import OUTPUT as ADX, PRIOR, VERSIONS, WRITE_LEDGER, four_slot_groups, quantiles, store_stream
from research_candidates import FAMILIES
from research_hikkake_session import SessionBars, checkpoint, combine, cost_assumptions, numeric_gates, render_metric, run_candidate
from research_strategy_session import INITIAL_BALANCE, artifact_link, read_json


ID = 'R261210-02-XAUUSD-H1'
COST_ID = ID + '-SESSIONP90'
SYMBOL = 'XAUUSD'
RUN = ADX / 'runs' / ID
COVERAGE = ADX / 'coverage' / f'{ID}.json'
DEST = ADX.parent / 'gold_followup'
SAMPLE_START, SAMPLE_END = pd.Timestamp('2015-01-01'), pd.Timestamp('2016-01-01')
COARSE_END = pd.Timestamp('2026-01-01')
TOLERANCE = .002001


def m15_input():
    original = read_json(COVERAGE)['prepared']['M15']
    path = Path(original['path'])
    if file_hash(path) != original['sha256']:
        raise ValueError('Original M15 input changed')
    return pd.read_csv(path, parse_dates=['time']).set_index('time'), original


def compact_minutes(path, with_ohlc=False):
    data = read_json(path)
    if data['shift'] != 60_000:
        raise ValueError(f'Unexpected minute archive cadence: {path}')
    scale = data['multiplier']
    index = pd.DatetimeIndex(pd.to_datetime(data['timestamp'] + data['shift'] * np.cumsum(data['times']), unit='ms'))
    if not index.is_unique or not index.is_monotonic_increasing:
        raise ValueError(f'Invalid minute timestamps: {path}')
    fields = PRICES if with_ohlc else ('open',)
    result = pd.DataFrame({name: (round(data[name] / scale) + np.cumsum(data[name + 's'])) * scale
                           for name in fields}, index=index)
    if with_ohlc:
        result['volume'] = data['volumes']
        result = result[(result.high != result.low) | (result.volume > 0)]
    return result


def archived_session_cost():
    original, source = m15_input()
    source = {'path': source['path'], 'sha256': source['sha256']}
    original = original.loc[SAMPLE_START:SAMPLE_END - pd.Timedelta(minutes=15)]
    root = OUT / 'quote_evidence/XAUUSD/quotes'
    sizing = read_json(RUN / 'sizing_sample.json')['independent']['signals']
    exact = {pd.Timestamp(row['fill_bar_open_utc']) for row in sizing
             if row['status'] == 'executable' and row['fill_delay_minutes'] == 0}
    observations, receipts = [], []
    for bid_path in sorted(root.glob('2015-*_BID.json')):
        ask_path = bid_path.with_name(bid_path.name.replace('_BID', '_ASK'))
        if not ask_path.is_file():
            continue
        bid = compact_minutes(bid_path).open
        ask = compact_minutes(ask_path).open
        day = pd.Timestamp(bid_path.name[:10])
        hours = pd.date_range(day, periods=24, freq='h').intersection(original.index).intersection(bid.index).intersection(ask.index)
        valid = [when for when in hours if ask[when] >= bid[when] > 0
                 and abs(bid[when] - original.at[when, 'open']) <= .020001]
        receipts.append({'day_utc': day, 'bid_file': str(bid_path), 'bid_sha256': file_hash(bid_path),
                         'ask_file': str(ask_path), 'ask_sha256': file_hash(ask_path), 'matched_hour_opens': len(valid)})
        for when in valid:
            spread = ask[when] - bid[when]
            next_minute = when + pd.Timedelta(minutes=1)
            observations.append({'utc': when, 'spread_usd_per_oz': float(spread), 'exact_entry': when in exact,
                                 'buy_next_minute_ask_change': float(ask[next_minute] - ask[when]) if next_minute in ask else None,
                                 'sell_next_minute_bid_change': float(bid[when] - bid[next_minute]) if next_minute in bid else None})

    session = [row for row in observations if 8 <= row['utc'].hour <= 16 and row['utc'].weekday() < 5]
    eligible_spreads = [row['spread_usd_per_oz'] for row in session]
    session_days = len({row['utc'].date() for row in session})
    by_hour = {}
    for hour in range(24):
        values = [row['spread_usd_per_oz'] for row in observations if row['utc'].hour == hour]
        by_hour[f'{hour:02}:00'] = {'count': len(values), **quantiles(values)}
    exact_matches = sum(row['exact_entry'] for row in session)
    report = {'candidate_id': ID, 'planned_variant': COST_ID, 'training_only': [SAMPLE_START, SAMPLE_END],
              'source_coverage': source, 'quote_archive': str(root), 'receipts': receipts,
              'sampling_limit': 'Prior Hikkake screening captured these dates. They are not a random sample. '
                                'Both sides use Dukascopy minute opens, independent of IC Markets fill fees.',
              'available_days': session_days, 'matched_eligible_hour_open_quotes': len(session),
              'exact_entry_matches': exact_matches, 'eligible_entries': len(exact),
              'entry_session_spread_usd_per_oz': quantiles(eligible_spreads), 'all_hours_spread_usd_per_oz': by_hour,
              'entry_session_next_minute_buy_ask_changes': quantiles([row['buy_next_minute_ask_change'] for row in session
                                                                    if row['buy_next_minute_ask_change'] is not None]),
              'entry_session_next_minute_sell_bid_changes': quantiles([row['sell_next_minute_bid_change'] for row in session
                                                                     if row['sell_next_minute_bid_change'] is not None]),
              'enough_session_coverage': session_days >= 10 and len(session) >= 30, 'observations': observations}
    path = DEST / 'session_spreads.json'
    save_json(path, report)
    WRITE_LEDGER(ID, 'gold-session-spread-review', f'2015 session supplement. {len(session)} paired hourly opens across '
                 f'{session_days} days. {exact_matches}/{len(exact)} actual baseline entries matched. '
                 f'{artifact_link(path, "Training-only spread and quote evidence")}.', DEST)
    print('2015 entry-session opens', len(session), 'on', session_days, 'days', quantiles(eligible_spreads), flush=True)


def verified_children(coarse, fine, source, count, missing):
    groups = fine.resample('15min')
    complete = groups.agg(BAR_AGG).loc[groups.size().eq(count)]
    overlap = coarse.index.intersection(complete.index)
    errors = (coarse.loc[overlap, PRICES] - complete.loc[overlap, PRICES]).abs().max(axis=1)
    result = []
    for when in missing.intersection(complete.index):
        controls = errors.loc[when - pd.Timedelta(hours=4):when + pd.Timedelta(hours=4)]
        nearest_before = controls[controls.index < when].tail(2)
        nearest_after = controls[controls.index > when].head(2)
        accepted = len(nearest_before) == len(nearest_after) == 2 and bool((controls <= TOLERANCE).all())
        result.append({'open_utc': when, 'source': source, 'complete_children': count, 'accepted': accepted,
                       'nearby_ohlc_controls': {str(stamp): float(error) for stamp, error in controls.items()},
                       'ohlcv': {name: float(value) for name, value in complete.loc[when].items()}})
    return result


def gap_audit():
    coarse, descriptor = m15_input()
    missing = pd.DatetimeIndex(descriptor['missing_open_utc'])
    old = PRIOR / 'binary_history/XAUUSD_M5_20111001-20160112.csv'
    other_old = PRIOR / 'cfd_chart_history/XAUUSD_M5_20110919-20160111.csv'
    recent, = Path('data/historical').glob('XAUUSD_M5_*.csv')
    sources, checks = [], []
    for path, cutoff in ((old, SAMPLE_END), (other_old, SAMPLE_END), (recent, COARSE_END)):
        child, source = read_quotes(path, 'M5', cutoff)
        sources.append(source)
        checks.extend(verified_children(coarse, child, str(path), 3, missing))
    cache = OUT / 'quote_evidence/XAUUSD/quotes'
    for day in sorted(set(missing.date)):
        path = cache / f'{day}_BID.json'
        if path.is_file():
            sources.append({'path': str(path), 'sha256': file_hash(path)})
            checks.extend(verified_children(coarse, compact_minutes(path, with_ohlc=True), str(path), 15, missing))
    candidates = {}
    for row in checks:
        if row['accepted']:
            candidates.setdefault(row['open_utc'], []).append(row)
    additions = []
    for when, matches in sorted(candidates.items()):
        prices = [[row['ohlcv'][field] for field in PRICES] for row in matches]
        if np.ptp(prices, axis=0).max() <= TOLERANCE:
            additions.append({'open_utc': when, 'ohlcv': matches[0]['ohlcv'],
                              'sources': [row['source'] for row in matches]})
    original_summary = read_json(RUN / 'summary.json')
    exposed = {pd.Timestamp(gap) for row in original_summary['folds']
               for record in row['oos']['gap_exposure'] for gap in record['gap_utc']}
    holiday_reference = [when for when in missing if (when.date() == pd.Timestamp('2024-11-29').date()
                         and pd.Timestamp('2024-11-29 19:45') <= when < pd.Timestamp('2024-11-29 22:00'))]
    states = {row['open_utc'] for row in additions}
    result = {'candidate_id': ID, 'original_coverage': str(COVERAGE), 'original_coverage_sha256': file_hash(COVERAGE),
              'missing_m15_slots': len(missing), 'sources': sources, 'complete_finer_aggregates': len(checks),
              'verified_additions': additions, 'diagnostic_rows': checks,
              'scheduled_like_thanksgiving_2024_utc': holiday_reference,
              'closure_evidence': {'broker_notice': 'https://www.dukascopy.com/swiss/english/about/ournews/thanksgiving-day-in-the-us-dbl202994',
                                   'matching_spot_venue': 'https://www.lmax.com/documents/Trading-hours/LMAXExchange-US-Thanksgiving-Day-2024.pdf',
                                   'interpretation': 'Observed spot-gold pause fits LMAX cutoff and Dukascopy special-holiday notice. '
                                                     'Exact Dukascopy historical calendar still unavailable.'},
              'unclassified_m15_by_utc_hour_after_accepted_additions': Counter(stamp.hour for stamp in missing if stamp not in states),
              'oos_position_exposed_utc': sorted(exposed), 'oos_position_exposure_repaired_utc': sorted(exposed & states),
              'oos_position_exposure_unresolved_utc': sorted(exposed - states - set(holiday_reference))}
    path = DEST / 'gap_audit.json'
    save_json(path, result)
    WRITE_LEDGER(ID, 'gold-m15-gap-audit', f'{len(missing)} modeled missing M15 slots. Local finer candles support '
                 f'{len(additions)} verified replacements. {len(exposed - states - set(holiday_reference))} '
                 f'position-exposed slots remain unresolved after the probable holiday closure. '
                 f'{artifact_link(path, "Gap and source evidence")}.', DEST)
    print('M15 missing', len(missing), 'local complete aggregates', len(checks), 'verified', len(additions),
          'still exposed', sorted(exposed - states - set(holiday_reference)), flush=True)


def archive_probe():
    wanted = (pd.Timestamp('2015-03-09 13:00'), pd.Timestamp('2015-08-07 14:00'), pd.Timestamp('2016-11-22 20:00'))
    receipts = []
    for when in wanted:
        tick_url = f'https://datafeed.dukascopy.com/datafeed/XAUUSD/{when.year}/{when.month - 1:02}/{when.day:02}/{when.hour:02}h_ticks.bi5'
        minute_url = f'https://jetta.dukascopy.com/v1/candles/minute/XAU-USD/BID/{when.year}/{when.month}/{when.day}'
        for url in (tick_url, minute_url):
            receipt = {'utc': when, 'url': url}
            try:
                response = requests.get(url, timeout=8, headers={'Referer': 'https://widgets.dukascopy.com/en/historical-data-export'})
                receipt.update(status=response.status_code, bytes=len(response.content), content_type=response.headers.get('Content-Type'))
            except requests.RequestException as error:
                receipt['error'] = str(error)
            receipts.append(receipt)
    save_json(DEST / 'archive_probe.json', {'requested_at_utc': datetime.now(timezone.utc), 'receipts': receipts})


def bounded_quotes(path, start, end):
    """Read a short UTC interval without parsing any later prices."""
    first, limit = str(start), str(end)
    with path.open(encoding='utf-8-sig') as file:
        header = next(file)
        lines = takewhile(lambda line: line[:19] < limit, file)
        text = header + ''.join(line for line in lines if line[:19] >= first)
    frame = pd.read_csv(StringIO(text), parse_dates=['time']).set_index('time')
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError(f'Invalid UTC chronology: {path}')
    return frame


def histdata_slice(timeframe, begin, end):
    path, = Path('data/historical/histdata').glob(f'XAUUSD_{timeframe}_20160103-*.csv')
    metadata = path.with_suffix('.csv.meta.json')
    meta = read_json(metadata)
    validate_output_metadata(path, meta)
    return bounded_quotes(path, begin, end), {'path': str(path), 'sha256': meta['sha256'],
                                             'metadata': str(metadata), 'metadata_sha256': file_hash(metadata)}


def verify_histdata_patch():
    coarse, descriptor = m15_input()
    starts = pd.date_range('2016-11-22 20:00', periods=2, freq='15min')
    minute_grid = pd.date_range(starts[0], periods=30, freq='min')
    begin, end = pd.Timestamp('2016-11-22 18:00'), pd.Timestamp('2016-11-22 23:00')
    m15, m15_receipt = histdata_slice('M15', begin, end)
    m1, m1_receipt = histdata_slice('M1', begin, end)
    if not minute_grid.isin(m1.index).all() or not starts.isin(m15.index).all():
        raise ValueError('The alternate archive artifact lacks complete minute timestamps')
    aggregate = m1.loc[minute_grid].resample('15min').agg(BAR_AGG)
    overlap_error = (aggregate[PRICES] - m15.loc[starts, PRICES]).abs().max().max()
    if overlap_error > 1e-8 or (aggregate.high <= aggregate.low).any() or starts.isin(coarse.index).any():
        raise ValueError('HistData M1-to-M15 or original gap verification failed')
    same_source_m1, = Path('data/historical').glob('XAUUSD_M1_*.csv')
    same = bounded_quotes(same_source_m1, begin, end)
    matched = coarse.loc[begin:end].index.intersection(m15.index)
    nearby = (coarse.loc[matched, PRICES] - m15.loc[matched, PRICES]).abs().max(axis=1)
    nearby = nearby.loc['2016-11-22 19:00':'2016-11-22 21:30']
    mt5, = Path('data/historical/mt5_icmarkets_utc').glob('XAUUSD_M15_20160714-*.csv')
    broker = bounded_quotes(mt5, begin, end)
    open_trade, = [trade for trade in read_json(RUN / 'fold_01/test.json')['trades']
                   if trade['open_time'] == '2016-11-11 15:00:00']
    stress_path = DEST / COST_ID / 'fold_01.json'
    stress_trades = [trade for trade in read_json(stress_path)['trades']
                     if trade['open_time'] <= str(starts[0]) and trade['close_time'] >= str(starts[-1])]
    report = {'candidate_id': ID, 'role': 'cross-source diagnostic only, no claim of independent underlying feeds',
              'original_coverage_sha256': file_hash(COVERAGE), 'original_m15_sha256': descriptor['sha256'],
              'histdata_m15': m15_receipt, 'histdata_m1': m1_receipt, 'm15_ohlc_aggregation_error': float(overlap_error),
              'dukascopy_m1': {'path': str(same_source_m1), 'missing_target_minutes': minute_grid.difference(same.index).tolist()},
              'nearby_m15_max_abs_ohlc_difference_by_bar': {str(when): float(error) for when, error in nearby.items()},
              'broker_hourly_context': {'path': str(mt5), 'filename_claims_m15': True,
                                        'observed_open_utc': broker.index.tolist(),
                                        '20_00_bid_ohlc': broker.loc['2016-11-22 20:00', PRICES].to_dict()},
              'positions_exposed_primary': [open_trade], 'positions_exposed_session_stress': stress_trades,
              'histdata_added_bars': [{'utc': when, **{name: float(value) for name, value in row.items()}}
                                      for when, row in aggregate.iterrows()]}
    path = DEST / 'histdata_gap_evidence.json'
    save_json(path, report)
    return coarse, aggregate, path


def histdata_diagnostic(deadline):
    source, patch, receipt = verify_histdata_patch()
    # The provenance-checked HistData inputs above remain separate from these
    # explicitly mixed research CSVs and their two-slot substitution receipt.
    output = DEST / 'two_bar_source_diagnostic'
    coverage_path = output / 'coverage' / f'{ID}.json'
    if not coverage_path.is_file():
        coverage = read_json(COVERAGE)
        child = pd.concat([source, patch]).sort_index()
        folds = schedule(SYMBOL)
        beginning = pd.Timestamp(coverage['coverage_warmup_start_utc'])
        child_grid = session_grids(SYMBOL, 'M15', beginning, COARSE_END)
        expected_children, core_children, scheduled_children, holiday_children = child_grid
        parent_grid = four_slot_groups(expected_children, 'h')
        actual = child.resample('h').agg(BAR_AGG).loc[four_slot_groups(child.index, 'h').intersection(parent_grid)]
        parent_grids = (parent_grid, core_children.floor('h').unique().intersection(parent_grid),
                        scheduled_children.floor('h').unique().difference(parent_grid),
                        holiday_children.floor('h').unique().difference(parent_grid))
        provenance = {'parent_coverage': str(COVERAGE), 'parent_coverage_sha256': file_hash(COVERAGE),
                      'verified_histdata_diagnostic': str(receipt), 'evidence_sha256': file_hash(receipt),
                      'only_inserted_m15_slots': patch.index.tolist()}
        coverage['prepared']['M15'] = store_stream(child, output / 'prepared/XAUUSD_M15_20111102-20251231.csv',
                                                   provenance, child_grid, beginning, COARSE_END, folds,
                                                   pd.Timedelta(minutes=15), 0)
        coverage['prepared']['H1'] = store_stream(actual, output / 'prepared/XAUUSD_H1_20111102-20251231.csv',
                                                  provenance, parent_grids, beginning, COARSE_END, folds,
                                                  pd.Timedelta(hours=1), 120)
        for item in coverage['prepared'].values():
            staged = Path(item['path'])
            save_json(staged.with_suffix('.csv.meta.json'), {'provider': 'Mixed Dukascopy and verified HistData diagnostic',
                      'time_basis': 'utc', 'price_basis': 'bid', 'sha256': item['sha256'], 'inputs': provenance})
        coverage.update(previously_seen_test_windows=True, diagnostic_two_bar_substitution=True)
        coverage['parent_bars_dropped']['expected_parents_missing_child'] = len(parent_grid) - len(actual)
        save_json(coverage_path, coverage)
    costs = read_json(ADX / 'cost' / f'{ID}.json')
    cost_evidence = read_json(DEST / 'session_spreads.json')
    costs['spread_pips'] = {'p90': cost_evidence['entry_session_spread_usd_per_oz']['p90'] / .1}
    costs['matched'] = cost_evidence['matched_eligible_hour_open_quotes']
    costs['session_spread_receipt'] = str(DEST / 'session_spreads.json')
    cost_path = output / 'cost_screen.json'
    if not cost_path.is_file():
        save_json(cost_path, {'candidates': {ID: costs}})
    args = SimpleNamespace(output=output, stop_starting_at=deadline, screen_only=False,
                           command=shlex.join([sys.executable, *sys.argv]))
    WRITE_LEDGER(ID, 'gold-verified-histdata-diagnostic', 'Verified HistData M1 exactly aggregates to the two missing '
                 f'M15 quotes. Replay as a cross-source diagnostic, with previously seen OOS dates. '
                 f'{artifact_link(receipt, "Whole-minute and neighboring-source evidence")}. Command `{args.command}`.', output)
    versions = {path: file_hash(Path(path)) for path in (*VERSIONS, 'research_gold_adx_inputs.py')}
    run_candidate('research_adx_pullback_h1', SYMBOL, {}, args, versions,
                  prepare_coverage=lambda *_: read_json(coverage_path), write_ledger=WRITE_LEDGER, always_stress=True)


def reprice(deadline):
    evidence = DEST / 'session_spreads.json'
    receipt = read_json(evidence)
    if not receipt['enough_session_coverage']:
        raise ValueError('The training archive did not establish the frozen session spread')
    source = RUN / 'summary.json'
    original = read_json(source)
    frozen = read_json(RUN / 'walk_forward_manifest.json')
    if file_hash(COVERAGE) != frozen['coverage_sha256']:
        raise ValueError('Original baseline coverage changed')
    coverage = read_json(COVERAGE)
    for descriptor in coverage['prepared'].values():
        if file_hash(Path(descriptor['path'])) != descriptor['sha256']:
            raise ValueError('Original baseline candle data changed')
    family = FAMILIES[frozen['family']]
    p90_pips = receipt['entry_session_spread_usd_per_oz']['p90'] / .1
    model = cost_assumptions(family, SYMBOL, True, p90_pips)
    folder = DEST / COST_ID
    manifest = {'id': COST_ID, 'parent_id': ID, 'parent_summary': str(source), 'parent_sha256': file_hash(source),
                'evidence': str(evidence), 'evidence_sha256': file_hash(evidence), 'previously_seen_test_windows': True,
                'frozen_thresholds': [row['chosen']['value'] for row in original['folds']], 'costs': model,
                'command': shlex.join([sys.executable, *sys.argv])}
    manifest_path = folder / 'manifest.json'
    if manifest_path.is_file() and read_json(manifest_path) != manifest:
        raise ValueError('The cost variant manifest changed. Use a new destination.')
    save_json(manifest_path, manifest)
    data = SessionBars(coverage)
    outputs = []
    balance = INITIAL_BALANCE
    for row in original['folds']:
        ordinal = row['fold']
        start, end = (datetime.fromisoformat(row[key]) for key in ('test_start_utc', 'test_end_utc'))
        path = folder / f'fold_{ordinal:02d}.json'
        result = checkpoint(path, deadline, data, family, SYMBOL, row['chosen']['value'], start, end, balance,
                            stress=True, observed_spread=p90_pips)
        if result['costs'] != model:
            raise ValueError('Saved variant costs changed')
        outputs.append(result)
        balance = result['ending_equity_usd']
        WRITE_LEDGER(COST_ID, f'fold-{ordinal}', f'Previously seen OOS with session p90. {render_metric(result)}. '
                     f'{len(result["positions_at_end"])} open and {len(result["orders_at_end"])} unfilled at cutoff. '
                     f'{artifact_link(path, "Fold observations")}.', DEST)
        total = combine(outputs)
        summary = folder / 'summary.json'
        save_json(summary, {'id': COST_ID, 'parent_id': ID, 'combined': total, 'numeric_gates': numeric_gates(total),
                            'folds_completed': len(outputs), 'thresholds_reselected': False, 'costs': model,
                            'retention_pct': None, 'retention_note': 'Cost-only replay uses original locked selections.'})
    WRITE_LEDGER(COST_ID, 'decision', f'Previously seen ten-year cost sensitivity. {render_metric(total)}. '
                 f'{artifact_link(summary, "Combined results")}, {artifact_link(manifest_path, "Model and command")}.', DEST)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('spreads', 'gaps', 'probe', 'reprice', 'histdata-diagnostic'))
    parser.add_argument('--stop-starting-at', type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.stage in ('reprice', 'histdata-diagnostic'):
        if args.stop_starting_at is None or args.stop_starting_at.tzinfo is None:
            parser.error('The replay requires a timezone-aware --stop-starting-at deadline')
        (reprice if args.stage == 'reprice' else histdata_diagnostic)(args.stop_starting_at)
    else:
        {'spreads': archived_session_cost, 'gaps': gap_audit, 'probe': archive_probe}[args.stage]()


if __name__ == '__main__':
    main()
