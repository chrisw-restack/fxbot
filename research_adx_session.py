"""Serial feasibility and cost-aware walk-forward for the frozen ADX pullback."""

import argparse
from datetime import datetime
from functools import partial
import logging
from pathlib import Path
import shlex
import sys

import numpy as np
import pandas as pd
import requests

from audit_hikkake_research import BAR_AGG, HOLDOFF, OUT, local_stream, schedule, session_grids, stream_coverage
from audit_strategy_research import MINUTES, file_hash, save_json
import config
from research_candidates import FAMILIES, UNIVERSE
from research_hikkake_session import MIN_EXECUTABLE, RESEARCH_VERSIONS, cost_assumptions, ledger, run_candidate
from research_strategy_session import RISK, artifact_link, deadline_check, read_json
from strategies.research_adx_pullback import in_entry_session


KEYS = ('research_adx_pullback_h4', 'research_adx_pullback_h1')
OUTPUT = OUT.parent / 'strategy_research_20261210/adx'
PRIOR = OUT.parent / 'strategy_research_20261120'
REPAIR = OUT / 'repaired_inputs/coverage/R261123-01-AUDUSD-H4.json'
WRITE_LEDGER = partial(ledger, boundary='<!-- Dec 10 session checkpoints end -->')
VERSIONS = (*RESEARCH_VERSIONS, 'research_adx_session.py', 'strategies/research_adx_pullback.py')


def four_slot_groups(index, period):
    counts = index.floor(period).value_counts()
    return counts[counts == 4].index.sort_values()


def store_stream(bars, path, provenance, grid, beginning, stop, folds, duration, warmup):
    stats = stream_coverage(bars.index, grid, beginning, stop, folds, {'bars': warmup, 'duration': duration})
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.part')
    bars.to_csv(temporary, index_label='time')
    temporary.replace(path)
    return {'path': str(path), 'sha256': file_hash(path), 'source': provenance, **stats}


def coverage_for(family, symbol, cache, output):
    name = family.candidate_id(symbol)
    audit_path = output / 'coverage' / f'{name}.json'
    if audit_path.is_file():
        return read_json(audit_path)
    folds = schedule(symbol)
    first, stop = folds[0][0], folds[-1][-1]
    beginning = first - pd.Timedelta(days=60)
    entry_tf, fill_tf = family.tf_entry, family.tf_fill
    result = {'candidate_id': name, 'symbol': symbol, 'entry': entry_tf, 'fill': fill_tf, 'prepared': {}, 'reasons': [],
              'coverage_warmup_start_utc': beginning, 'protected_holdout_utc': HOLDOFF,
              'source_label': 'Dukascopy USA100 proxy for IC Markets USTEC' if symbol == 'USA100' else 'Dukascopy bid',
              'calendar_scope': 'Weekends and modeled daily breaks are scheduled. Projected holiday hours are listed '
                                'separately and need provider history for verification. Observed bars are never gap-filled.'}
    try:
        child, source = local_stream(symbol, fill_tf, beginning, stop, {})
    except (ValueError, OSError) as error:
        result.update(eligible_for_diagnostic_wf=False, reasons=[str(error)])
        save_json(audit_path, result)
        return result
    if symbol == 'AUDUSD' and fill_tf == 'H1' and REPAIR.is_file():
        repaired = read_json(REPAIR)['prepared'][fill_tf]
        repair_file = Path(repaired['path'])
        if file_hash(repair_file) != repaired['sha256']:
            raise ValueError(f'Prior accepted AUDUSD input changed: {repair_file}')
        quotes = pd.read_csv(repair_file, parse_dates=['time']).set_index('time')
        times = pd.DatetimeIndex(repaired['source']['additions'])
        additions = times.difference(child.index)
        child = pd.concat([child, quotes.loc[additions]]).sort_index()
        source = {**source, 'prior_verified_repair_audit': str(REPAIR), 'prior_audit_sha256': file_hash(REPAIR),
                  'repair_bar_file_sha256': repaired['sha256'], 'accepted_added_utc': additions.tolist()}

    duration = pd.Timedelta(minutes=MINUTES[entry_tf])
    period = f'{MINUTES[entry_tf]}min'
    child_grid = session_grids(symbol, fill_tf, beginning, stop)
    expected_children, core_children, scheduled_children, holiday_children = child_grid
    expected_parents = four_slot_groups(expected_children, period)
    parent = child.resample(period).agg(BAR_AGG)
    observed_parents = four_slot_groups(child.index, period).intersection(expected_parents)
    parent = parent.loc[observed_parents]
    core_parents = core_children.floor(period).unique().intersection(expected_parents)
    closed_parents = scheduled_children.floor(period).unique().difference(expected_parents)
    holiday_parents = holiday_children.floor(period).unique().difference(expected_parents)
    warmup = family.strategy(family.baseline)[0].warmup_requirements()[entry_tf]

    def stream_path(tf, bars, folder):
        return output / 'prepared' / folder / f'{symbol}_{tf}_{bars.index[0]:%Y%m%d}-{bars.index[-1]:%Y%m%d}.csv'

    result['prepared'][fill_tf] = store_stream(child, stream_path(fill_tf, child, entry_tf), source, child_grid,
                                              beginning, stop, folds, pd.Timedelta(minutes=MINUTES[fill_tf]), 0)
    parent_grid = (expected_parents, core_parents, closed_parents, holiday_parents)
    result['prepared'][entry_tf] = store_stream(parent, stream_path(entry_tf, parent, entry_tf),
                                                {**source, 'aggregation': 'four complete expected child opens only'},
                                                parent_grid, beginning, stop, folds, duration, warmup)
    if not parent.index.is_unique or len(parent) == 0:
        raise ValueError('No unique fully covered parents')

    due_all = (expected_parents + duration).intersection(expected_children)
    due = pd.DatetimeIndex([when for when in due_all if in_entry_session(symbol, when)])
    missing_parent_at_due = due.difference(parent.index + duration)
    missing_fill = due.difference(child.index)

    def counts(start, end):
        def count(index):
            return int(index.searchsorted(end) - index.searchsorted(start))
        return {'expected': count(due), 'missing_signal_parent': count(missing_parent_at_due),
                'missing_executable_open': count(missing_fill),
                'incomplete_either': count(missing_parent_at_due.union(missing_fill))}

    years = {year: counts(pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1))
             for year in range(beginning.year, stop.year + (stop.month > 1 or stop.day > 1))}
    result['entry_session'] = {'by_year': years, 'by_fold': [
        {'fold': n, 'train': counts(train, test), 'test': counts(test, cutoff)}
        for n, (train, test, cutoff) in enumerate(folds, 1)],
        'incomplete_signal_due_utc': missing_parent_at_due.tolist(), 'missing_fill_open_utc': missing_fill.tolist(),
        'duration_minutes': MINUTES[entry_tf]}
    result['parent_bars_dropped'] = {'scheduled_or_modeled_holiday_partial': int(len(child.index.floor(period).unique()
                                                                                  .difference(expected_parents))),
                                      'expected_parents_missing_child': int(len(expected_parents) - len(parent))}
    for tf, stream in result['prepared'].items():
        for year, stats in stream['by_year'].items():
            if stats['core_missing_pct'] is not None and stats['core_missing_pct'] > 1:
                result['reasons'].append(f'{tf} {year} misses {stats["core_missing_pct"]:.2f}% of core grid')
        for fold in stream['folds']:
            for role, span in fold['warmup'].items():
                if span['available_completed'] < span['required_completed']:
                    result['reasons'].append(f'{tf} fold {fold["fold"]} {role} lacks completed warmup')
    for year, stats in years.items():
        if year >= first.year and stats['expected'] and stats['incomplete_either'] / stats['expected'] > .01:
            result['reasons'].append(f'{year} misses over 1% of exact decision and fill slots')
    result['eligible_for_diagnostic_wf'] = not result['reasons']
    save_json(audit_path, result)
    return result


def quantiles(values):
    return {f'p{int(q * 100)}': float(np.quantile(values, q)) for q in (.5, .9)} if len(values) else {}


def fxcm_opens(symbol, wanted, output, deadline):
    archive = OUT / 'fxcm_quote_evidence/raw'
    local = output / 'fxcm'
    local.mkdir(parents=True, exist_ok=True)
    prices, receipts = {}, []
    for week in sorted({when.isocalendar().week - 1 for when in wanted}):
        deadline_check(deadline)
        filename = f'{symbol}_2015_{week:02d}.csv.gz'
        path = archive / filename if (archive / filename).is_file() else local / filename
        url = f'https://candledata.fxcorporate.com/m1/{symbol}/2015/{week}.csv.gz'
        receipt = {'url': url, 'path': str(path)}
        try:
            if not path.is_file():
                response = requests.get(url, timeout=6)
                receipt['status'] = response.status_code
                response.raise_for_status()
                if response.content[:2] != b'\x1f\x8b':
                    raise ValueError('FXCM response is not gzip')
                temporary = path.with_suffix('.part')
                temporary.write_bytes(response.content)
                temporary.replace(path)
            frame = pd.read_csv(path, usecols=['DateTime', 'BidOpen', 'AskOpen'])
            frame.index = pd.to_datetime(frame.pop('DateTime'), format='%m/%d/%Y %H:%M:%S.%f')
            found = frame[frame.index.isin(wanted)].dropna()
            for when, rows in found.groupby(level=0):
                unique = rows.drop_duplicates()
                if len(unique) == 1:
                    bid, ask = unique.iloc[0]
                    if ask >= bid > 0:
                        prices[when] = (float(bid), float(ask))
            receipt.update(sha256=file_hash(path), first_utc=frame.index.min(), last_utc=frame.index.max(), matches=len(found))
        except (ValueError, OSError, requests.RequestException) as error:
            receipt['error'] = str(error)
        receipts.append(receipt)
    return prices, receipts


def dukascopy_opens(symbol, wanted, output, deadline):
    root = OUT / 'quote_evidence' / symbol / 'quotes'
    local = output / 'dukascopy' / symbol
    local.mkdir(parents=True, exist_ok=True)
    market = 'USATECH.IDX-USD' if symbol == 'USA100' else 'XAU-USD'
    prices, receipts = {}, []
    days = {when.date() for when in wanted}
    for day in sorted(days):
        matched = {}
        for side in ('BID', 'ASK'):
            deadline_check(deadline)
            url = f'https://jetta.dukascopy.com/v1/candles/minute/{market}/{side}/{day.year}/{day.month}/{day.day}'
            filename = f'{day}_{side}.json'
            path = root / filename if (root / filename).is_file() else local / filename
            receipt = {'url': url, 'path': str(path)}
            try:
                if not path.is_file():
                    response = requests.get(url, timeout=5)
                    receipt['status'] = response.status_code
                    response.raise_for_status()
                    if 'times' not in response.json():
                        raise ValueError('Invalid candle payload')
                    temporary = path.with_suffix('.part')
                    temporary.write_bytes(response.content)
                    temporary.replace(path)
                payload = read_json(path)
                scale = payload['multiplier']
                index = pd.to_datetime(payload['timestamp'] + payload['shift'] * np.cumsum(payload['times']), unit='ms')
                opened = (round(payload['open'] / scale) + np.cumsum(payload['opens'])) * scale
                matched[side] = {when: float(price) for when, price in zip(index, opened) if when in wanted}
                receipt.update(sha256=file_hash(path), matches=len(matched[side]))
            except (ValueError, OSError, requests.RequestException) as error:
                receipt['error'] = str(error)
            receipts.append(receipt)
        for when, bid in matched.get('BID', {}).items():
            ask = matched.get('ASK', {}).get(when)
            if ask is not None and ask >= bid > 0:
                prices[when] = (bid, ask)
    return prices, receipts


def measure_costs(family, symbol, output, deadline):
    candidate = family.candidate_id(symbol)
    sample_path = output / 'runs' / candidate / 'sizing_sample.json'
    rows = read_json(sample_path)['independent']['signals']
    on_time = [row for row in rows if row['status'] == 'executable' and row['fill_delay_minutes'] == 0]
    due_times = {pd.Timestamp(row['fill_bar_open_utc']): row for row in on_time}
    if any(when.year != 2015 for when in due_times):
        raise ValueError('Training quote sample escaped calendar 2015')
    sorted_times = sorted(due_times)
    if len(sorted_times) > 24:
        sorted_times = [sorted_times[round(i * (len(sorted_times) - 1) / 23)] for i in range(24)]
    wanted = set(sorted_times)
    if symbol in ('XAUUSD', 'USA100'):
        prices, receipts = dukascopy_opens(symbol, wanted, output, deadline)
        provider = 'Dukascopy minute bid/ask opens, same-provider proxy'
    else:
        prices, receipts = fxcm_opens(symbol, wanted, output, deadline)
        provider = 'FXCM minute bid/ask opens, independent spread proxy'
    pip = config.PIP_SIZE[symbol]
    observations = []
    spreads = []
    for when in sorted_times:
        signal = due_times[when]
        risk_pips = abs(signal['fill_with_spread_and_slippage'] - signal['stop']) / pip
        bid, ask = prices.get(when, (None, None))
        difference = abs(bid - signal['fill_bid']) / pip if bid is not None else None
        spread = (ask - bid) / pip if ask is not None else None
        if symbol in ('XAUUSD', 'USA100') and difference is not None:
            tolerance = .2 if symbol == 'XAUUSD' else .1
            if difference > tolerance + 1e-6:
                spread = None
        if spread is not None:
            spreads.append(spread)
        observations.append({'utc': when, 'direction': signal['direction'], 'bid': bid, 'ask': ask,
                             'bid_disagreement_pips': difference, 'spread_pips': spread, 'stop_pips': risk_pips})

    stats = quantiles(spreads)
    exact_stats = dict(stats)
    if len(spreads) < 10 and symbol in ('XAUUSD', 'USA100'):
        proxy = 15.713 if symbol == 'XAUUSD' else 3.5022
        archive = ('gold_month_turn_tick_check/tick_audit.json' if symbol == 'XAUUSD'
                   else 'nasdaq_rsi_spread_check/quote_audit.json')
        stats.update(p90=max(stats.get('p90', 0), proxy), fallback=str(PRIOR / archive))
    primary = cost_assumptions(family, symbol)
    stress = cost_assumptions(family, symbol, True, stats.get('p90'))
    fractions = []
    for row in observations:
        pip_value = config.PIP_VALUE_USD[symbol]
        if symbol in ('USDJPY', 'USDCAD', 'USDCHF'):
            quote = due_times[row['utc']]['fill_bid']
            pip_value = 100_000 * pip / quote
        hurdle = stress['spread_pips'] + 2 * stress['slippage_pips'] + stress['round_trip_commission_usd_per_lot'] / pip_value
        row['stress_cost_hurdle_pct_of_stop'] = 100 * hurdle / row['stop_pips']
        fractions.append(row['stress_cost_hurdle_pct_of_stop'])
    result = {'candidate_id': candidate, 'sizing_file': str(sample_path), 'sizing_sha256': file_hash(sample_path),
              'sample_eligible': len(on_time), 'sampled': len(wanted), 'matched': len(spreads), 'provider': provider,
              'primary': primary, 'stress': stress, 'spread_pips': stats, 'exact_spread_pips': exact_stats,
              'observations': observations,
              'stress_cost_hurdle_pct_of_stop': quantiles(fractions), 'archives': receipts,
              'note': 'No archived observations establish the broker’s realized slippage or historical swap. '
                      'A sparse exact sample is cost evidence for diagnosis only.'}
    path = output / 'cost' / f'{candidate}.json'
    save_json(path, result)
    WRITE_LEDGER(candidate, 'cost-screen', f'{len(spreads)}/{len(wanted)} exact training spread matches. '
                 f'Configured {primary["spread_pips"]} pips, stress {stress["spread_pips"]:.3f} pips. '
                 f'{artifact_link(path, "Entry-session cost evidence")}.', output)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--families', nargs='+', choices=KEYS, default=KEYS)
    parser.add_argument('--symbols', nargs='+', choices=UNIVERSE, default=UNIVERSE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--screen-only', action='store_true')
    parser.add_argument('--stop-starting-at', type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    if args.stop_starting_at.tzinfo is None:
        parser.error('An explicit UTC offset is required')
    if config.LOT_SIZE_MODE != 'DYNAMIC' or config.RISK_PCT != RISK:
        parser.error('This research requires dynamic risk at 0.5%')
    args.command = shlex.join([sys.executable, *sys.argv])
    logging.getLogger().setLevel(logging.CRITICAL)
    versions = {path: file_hash(Path(path)) for path in VERSIONS}
    sizing_only = args.screen_only
    args.screen_only = True
    ready = []
    for key in args.families:
        family = FAMILIES[key]
        for symbol in args.symbols:
            name = family.candidate_id(symbol)
            try:
                deadline_check(args.stop_starting_at)
                case = args.output / 'runs' / name
                sample = case / 'sizing_sample.json'
                run_candidate(key, symbol, {}, args, versions, coverage_for, WRITE_LEDGER)
                if not sample.is_file():
                    continue
                costs_path = args.output / 'cost' / f'{name}.json'
                deadline_check(args.stop_starting_at)
                evidence = (read_json(costs_path) if costs_path.is_file()
                            else measure_costs(family, symbol, args.output, args.stop_starting_at))
                if file_hash(sample) != evidence['sizing_sha256']:
                    raise ValueError(f'{name} cost evidence belongs to a different sizing sample')
                summary = case / 'summary.json'
                if summary.is_file() and read_json(summary)['status'] in ('SKIPPED_DATA', 'SET_ASIDE_SIZING', 'PROVISIONAL_SIZING'):
                    continue
                if evidence['sample_eligible'] < MIN_EXECUTABLE:
                    save_json(summary, {'id': name, 'status': 'PROVISIONAL_SIZING',
                                        'reasons': ['Fewer than ten on-time executable signals']})
                    WRITE_LEDGER(name, 'disposition', 'Provisional. Fewer than ten on-time executable signals.', args.output)
                    continue
                ready.append((key, symbol, name))
            except TimeoutError as error:
                WRITE_LEDGER(name, 'deadline', f'{error}. Resume from the saved checkpoint. Command `{args.command}`.', args.output)
                return
    if sizing_only or not ready:
        return
    cost_file = args.output / 'cost_screen.json'
    cost_items = {path.stem: read_json(path) for path in sorted((args.output / 'cost').glob('*.json'))}
    if not cost_file.is_file():
        save_json(cost_file, {'candidates': cost_items})
    frozen = read_json(cost_file)['candidates']
    args.screen_only = False
    for key, symbol, name in ready:
        if frozen.get(name) != cost_items[name]:
            raise ValueError(f'{name} was not included in the frozen cost index. Preserve the original output and start a fresh one.')
        try:
            deadline_check(args.stop_starting_at)
            run_candidate(key, symbol, {}, args, versions, coverage_for, WRITE_LEDGER, always_stress=True)
        except TimeoutError as error:
            WRITE_LEDGER(name, 'deadline', f'{error}. Resume from the saved checkpoint. Command `{args.command}`.', args.output)
            return


if __name__ == '__main__':
    main()
