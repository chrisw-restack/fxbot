"""Measure the frozen 2015 EURUSD BLS screen without opening test prices."""

from collections import Counter
from functools import partial
from pathlib import Path
import shlex
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
from pandas.tseries.holiday import GoodFriday, USFederalHolidayCalendar
import requests

from audit_hikkake_research import OUT, read_quotes
from audit_strategy_research import file_hash, save_json
import config
from models import BarEvent, Signal
from research_hikkake_session import ResearchExecution, SignalAudit, ledger, volume_spec
from research_strategy_session import INITIAL_BALANCE, RISK, artifact_link


SYMBOL = 'EURUSD'
NAME = 'R261210-01-EURUSD-H1'
OUTPUT = OUT.parent / 'strategy_research_20261210'
CALENDAR = OUTPUT / 'bls_2015_morning_calendar.csv'
SOURCE = OUT.parent / ('strategy_research_20261207_london/prepared/'
                      'EURUSD_M15_20111122-20251231.csv')
START, END = pd.Timestamp('2015-01-01'), pd.Timestamp('2016-01-01')
PIP = config.PIP_SIZE[SYMBOL]
COSTS = {'spread_pips': config.BACKTEST_SPREAD_PIPS[SYMBOL], 'slippage_pips': .25,
         'round_trip_commission_usd_per_lot': config.COMMISSION_PER_LOT, 'annual_funding_rate': 0.0}
WRITE_LEDGER = partial(ledger, boundary='<!-- Dec 10 session checkpoints end -->')


def clock(day, hour, minute):
    return (day.replace(hour=hour, minute=minute).tz_localize('America/New_York')
            .tz_convert('UTC').tz_localize(None))


def window(quotes, day):
    start = clock(day, 8, 30)
    decision = clock(day, 9, 30)
    study_grid = pd.date_range(start - pd.Timedelta(minutes=15), periods=13, freq='15min')
    pre_grid = pd.date_range(clock(day, 7, 30), periods=4, freq='15min')
    missing = study_grid.difference(quotes.index)
    pre = quotes.reindex(pre_grid)
    bars = quotes.reindex(study_grid)
    closed = bars.iloc[:5]
    move = (closed.close.iloc[-1] - closed.close.iloc[0]) / PIP
    side = np.sign(move)
    stop = None
    if np.isfinite(side) and side:
        stop = float(closed.low.iloc[1:].min() - PIP if side > 0 else closed.high.iloc[1:].max() + PIP)
    endpoint = side * (bars.close.iloc[-1] - bars.open.iloc[5]) / PIP
    return {'date_ny': day, 'release_utc': start, 'decision_utc': decision,
            'missing_utc': missing.tolist(), 'pre_window_missing_utc': pre_grid.difference(quotes.index).tolist(),
            'pre_range_pips': float((pre.high.max() - pre.low.min()) / PIP) if not pre.isna().any().any() else None,
            'complete_signal': bool(study_grid[:5].isin(quotes.index).all()),
            'signal_bid': float(closed.close.iloc[-1]), 'move_pips': float(move), 'stop': stop,
            'signed_endpoint_pips': float(endpoint) if not len(missing) else None}


def size_signal(row, quotes, execution):
    when = row['decision_utc']
    timestamp = when.to_pydatetime()
    data = SimpleNamespace(fill_open_times=[], fill_bars=[])
    if when in quotes.index:
        bar = quotes.loc[when]
        data.fill_open_times.append(timestamp)
        data.fill_bars.append(BarEvent(SYMBOL, 'M15', timestamp, bar.open, bar.high, bar.low, bar.close, bar.volume))
    direction = 'BUY' if row['move_pips'] > 0 else 'SELL'
    signal = Signal(SYMBOL, direction, 'MARKET', row['signal_bid'], row['stop'], NAME,
                    (when - pd.Timedelta(minutes=15)).to_pydatetime(), entry_timeframe='M15')
    audit = SignalAudit(data, execution, END.to_pydatetime(), trace=True)
    audit.check_independent(signal, timestamp)
    return audit.signals[0]


def quote_evidence(events):
    timestamps = pd.DatetimeIndex([stamp for event in events for stamp in
                                    (event['release_utc'] - pd.Timedelta(minutes=1),
                                     event['release_utc'], event['decision_utc'])])
    prior = OUT / 'fxcm_quote_evidence/raw'
    local = OUTPUT / 'fxcm_m1'
    local.mkdir(exist_ok=True)
    # Verify membership by the archive's actual UTC rows. Its first 2015 file
    # starts Sunday January 4, whereas ISO week 1 starts December 29, 2014.
    weeks = sorted({int(stamp.isocalendar().week) - 1 for stamp in timestamps})
    pieces, receipts = [], []
    for week in weeks:
        filename = f'EURUSD_2015_{week:02d}.csv.gz'
        url = f'https://candledata.fxcorporate.com/m1/EURUSD/2015/{week}.csv.gz'
        path = prior / filename if (prior / filename).is_file() else local / filename
        receipt = {'url': url, 'path': str(path), 'week': week}
        try:
            if not path.is_file():
                response = requests.get(url, timeout=8)
                receipt['http_status'] = response.status_code
                response.raise_for_status()
                if not response.content.startswith(b'\x1f\x8b'):
                    raise ValueError('Response is not gzip')
                temporary = path.with_suffix('.part')
                temporary.write_bytes(response.content)
                temporary.replace(path)
            quotes = pd.read_csv(path, usecols=['DateTime', 'BidOpen', 'AskOpen'])
            quotes.index = pd.to_datetime(quotes.pop('DateTime'), format='%m/%d/%Y %H:%M:%S.%f')
            found = quotes[quotes.index.isin(timestamps)]
            receipt.update(sha256=file_hash(path), matches=len(found),
                           first_utc=quotes.index.min(), last_utc=quotes.index.max())
            pieces.append(found)
        except (OSError, ValueError, requests.RequestException) as error:
            receipt['error'] = str(error)
        receipts.append(receipt)
    spreads = {}
    if pieces:
        for stamp, rows in pd.concat(pieces).groupby(level=0):
            unique = rows.drop_duplicates().dropna()
            if len(unique) == 1 and unique.AskOpen.iloc[0] >= unique.BidOpen.iloc[0] > 0:
                spreads[stamp] = float((unique.AskOpen.iloc[0] - unique.BidOpen.iloc[0]) / PIP)
    return spreads, receipts


def distribution(values):
    data = np.asarray(values, dtype=float)
    if not len(data):
        return {'n': 0, 'mean': None, 'median': None, 'p90': None, 'positive_fraction': None}
    return {'n': len(data), 'mean': float(data.mean()), 'median': float(np.median(data)),
            'p90': float(np.quantile(data, .9)), 'positive_fraction': float((data > 0).mean())}


def paired_metrics(rows, hurdle):
    pairs = [row for row in rows if row['baseline_trigger'] and row['control'] is not None]
    event = [row['signed_endpoint_pips'] for row in pairs]
    control = [row['control']['signed_endpoint_pips'] for row in pairs]
    diff = np.asarray(event) - np.asarray(control)
    ci = None
    if len(diff):
        rng = np.random.default_rng(20261210)
        means = rng.choice(diff, size=(10_000, len(diff))).mean(axis=1)
        ci = np.quantile(means, [.025, .975]).tolist()
    return {'event_signed_pips': distribution(event), 'control_signed_pips': distribution(control),
            'paired_difference_pips': distribution(diff), 'bootstrap_paired_mean_95pct': ci,
            'event_after_stress_pips': distribution(np.asarray(event) - hurdle),
            'executable_matched': sum(row['sizing']['status'] == 'executable' for row in pairs)}


def main():
    if config.LOT_SIZE_MODE != 'DYNAMIC' or config.RISK_PCT != RISK:
        raise ValueError('The screen requires dynamic risk at the frozen 0.5%')
    calendar = pd.read_csv(CALENDAR, parse_dates=['date_ny'])
    releases = calendar[calendar.kind.isin(('cpi', 'payroll'))].sort_values('date_ny')
    if (releases.kind.value_counts().to_dict() != {'payroll': 12, 'cpi': 12}
            or not releases.date_ny.between(START, END, inclusive='left').all()
            or releases.date_ny.duplicated().any() or not releases.time_ny.eq('08:30').all()):
        raise ValueError('Official release calendar failed the frozen 2015 checks')
    quotes, source = read_quotes(SOURCE, 'M15', END)
    quotes = quotes.loc[START:]
    holidays = USFederalHolidayCalendar().holidays(START, END).union(GoodFriday.dates(START, END))
    control_days = pd.bdate_range(START, END, inclusive='left').difference(calendar.date_ny).difference(holidays)
    controls = [window(quotes, day) for day in control_days]
    controls = [row for row in controls if not row['missing_utc'] and row['pre_range_pips'] is not None]
    used = set()
    rows = []
    execution = ResearchExecution(INITIAL_BALANCE, SYMBOL, 1.5, START.to_pydatetime(), END.to_pydatetime(), COSTS)
    for release in releases.itertuples(index=False):
        day = release.date_ny
        row = window(quotes, day)
        row.update(kind=release.kind, bls_calendar_line=release.source_line, holiday=day in holidays,
                   baseline_trigger=row['complete_signal'] and abs(row['move_pips']) > 5,
                   sizing=None, control=None)
        if row['baseline_trigger']:
            row['sizing'] = size_signal(row, quotes, execution)
        if not row['missing_utc'] and row['pre_range_pips'] is not None:
            matches = [c for c in controls if c['date_ny'] not in used and c['date_ny'].dayofweek == day.dayofweek
                       and abs((c['date_ny'] - day).days) <= 42]
            match = min(matches, key=lambda c: (abs(row['pre_range_pips'] - c['pre_range_pips']),
                                               abs((c['date_ny'] - day).days), c['date_ny']), default=None)
            if match is not None:
                row['control'] = match
                used.add(match['date_ny'])
        for key in ('signal_bid', 'move_pips'):
            if not np.isfinite(row[key]):
                row[key] = None
        rows.append(row)

    spreads, receipts = quote_evidence(rows)
    for row in rows:
        release = row['release_utc']
        row['fxcm_open_spreads_pips'] = {'pre_release': spreads.get(release - pd.Timedelta(minutes=1)),
                                       'release': spreads.get(release), 'entry': spreads.get(row['decision_utc'])}
    spread_stats = {key: distribution([row['fxcm_open_spreads_pips'][key] for row in rows
                                       if row['fxcm_open_spreads_pips'][key] is not None])
                    for key in ('pre_release', 'release', 'entry')}
    hurdle = max(.5, spread_stats['entry']['p90'] or 0) + 2 + .7
    paired = paired_metrics(rows, hurdle)
    sizing_rows = [r['sizing'] for r in rows if r['baseline_trigger']]
    counts = Counter(row['status'] for row in sizing_rows)
    for status in ('submission_min_lot_rejected', 'submission_other_rejected', 'no_fill_bar_before_cutoff',
                   'fill_wrong_side_or_unusable_bracket', 'fill_min_lot_rejected', 'executable'):
        counts.setdefault(status, 0)
    budget = INITIAL_BALANCE * RISK
    sizing = {'raw_signals': len(sizing_rows), 'submittable': sum(row['submission_lots'] is not None for row in sizing_rows),
              'statuses': dict(counts), 'budget_usd': budget}
    for stage in ('submission', 'fill'):
        amounts = [float(row[f'min_lot_stop_usd_at_{stage}']) for row in sizing_rows
                   if row[f'min_lot_stop_usd_at_{stage}'] is not None
                   and (stage == 'submission' or row['submission_lots'] is not None)]
        sizing[f'{stage}_min_lot_risk_usd'] = {**distribution(amounts), 'over_budget': sum(x > budget for x in amounts),
                                               'max': max(amounts, default=None)}
    gates = {'executable_matched_gte_10': paired['executable_matched'] >= 10,
             'paired_mean_positive': (paired['paired_difference_pips']['mean'] or 0) > 0,
             'stressed_event_mean_positive': (paired['event_after_stress_pips']['mean'] or 0) > 0}
    result = {'id': NAME, 'stage': 'training-only event and sizing screen',
              'command': shlex.join([sys.executable, *sys.argv]), 'sample_utc': [START, END],
              'calendar_path': str(CALENDAR), 'calendar_sha256': file_hash(CALENDAR),
              'calendar_url': 'https://www.bls.gov/schedule/2015/home.htm', 'dukascopy_bid_source': source,
              'sizing': sizing, 'volume': volume_spec(SYMBOL), 'costs': COSTS, 'fxcm_quote_archives': receipts,
              'fxcm_open_spreads_pips': spread_stats, 'stressed_hurdle_pips': hurdle,
              'complete_release_paths': sum(not row['missing_utc'] for row in rows), 'events': len(rows),
              'complete_control_pool': len(controls), 'matched_all_events': len(used), 'paired': paired,
              'by_release': {kind: paired_metrics([row for row in rows if row['kind'] == kind], hurdle)
                             for kind in ('cpi', 'payroll')},
              'pregrid_gates': gates, 'oos_folds': 0, 'profit_factor': None, 'max_equity_drawdown_pct': None,
              'retention': None, 'observations': rows}
    path = OUTPUT / 'bls_2015_event_study_fxcm_repaired.json'
    original = OUTPUT / 'bls_2015_event_study.json'
    if original.is_file():
        result['prior_receipt'] = {'path': str(original), 'sha256': file_hash(original)}
    result['repair'] = 'FXCM 2015 file numbers count weeks from the January 4 Sunday session open.'
    save_json(path, result)
    status = ('SET_ASIDE_SIZING' if not counts['executable'] else 'PROVISIONAL_SCREEN' if all(gates.values())
              else 'SET_ASIDE_TRAINING_SCREEN')
    WRITE_LEDGER(NAME, '2015-screen-repaired-spreads', f'{status}. {len(rows)} releases, {len(sizing_rows)} raw, '
                 f'{sizing["submittable"]} submittable, {counts["executable"]} executable, '
                 f'{paired["executable_matched"]} executable and matched. '
                 f'Mean paired difference {paired["paired_difference_pips"]["mean"]:+.2f} pips and mean event return '
                 f'after the stress hurdle {paired["event_after_stress_pips"]["mean"]:+.2f} pips. '
                 f'{spread_stats["entry"]["n"]} exact spread matches at entry. '
                 f'{artifact_link(path, "Event, spread, and minimum-lot evidence")}. Command `{result["command"]}`.', OUTPUT)
    print({key: result[key] for key in ('events', 'complete_release_paths', 'sizing', 'fxcm_open_spreads_pips',
                                       'stressed_hurdle_pips', 'paired', 'by_release', 'pregrid_gates')})


if __name__ == '__main__':
    main()
