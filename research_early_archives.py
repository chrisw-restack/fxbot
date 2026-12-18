"""Audit verified early HistData coverage and test explicit gold substitutions."""

import argparse
from datetime import datetime
from pathlib import Path
import shlex
import sys
from types import SimpleNamespace

import pandas as pd

from audit_hikkake_research import BAR_AGG, OUT, schedule, session_grids
from audit_strategy_research import PRICES, file_hash, save_json
from data.histdata_provenance import metadata_path, validate_output_metadata, verified_archive_metadata
from fetch_data_histdata import read_histdata_zip, save_timeframe
from research_adx_session import OUTPUT as ADX, VERSIONS, WRITE_LEDGER, four_slot_groups, store_stream
from research_gold_adx_inputs import COVERAGE, DEST as GOLD, ID as GOLD_ID, histdata_slice, m15_input
from research_hikkake_session import run_candidate
from research_strategy_session import artifact_link, read_json


ROOT = ADX.parent / 'early_archive'
NASDAQ_ID = 'R261120-01-USA100-D1'
GOLD_TARGETS = {'2014-02-24': ['14:15'], '2015-05-06': ['12:45', '13:00', '13:15'],
                '2016-11-22': ['20:00', '20:15'],
                '2024-12-17': ['15:15', '15:30', '15:45', '16:00', '16:15', '16:30']}


def archive_years():
    records = {}
    for path in sorted((ROOT / 'raw').glob('*.zip')):
        annual = int(path.stem.rsplit('_', 1)[1])
        receipt = read_json(metadata_path(path))
        key = f'{receipt["source_symbol"]}-{annual}'
        record = {'archive': str(path), 'sha256': file_hash(path), 'official_https': receipt['tls_verified']}
        records[key] = record
        try:
            verified_archive_metadata(path)
        except ValueError as error:
            record.update(verified=False, reason=str(error))
            continue
        data = read_histdata_zip(path)
        source = data.attrs['histdata_source']
        symbol = 'USA100' if receipt['source_symbol'] == 'NSXUSD' else 'XAUUSD'
        folder = ROOT / 'converted' / str(annual)
        save_timeframe(data, symbol, 'M1', folder, [source])
        converted, = folder.glob(f'{symbol}_M1_*.csv')
        meta = read_json(metadata_path(converted))
        validate_output_metadata(converted, meta)
        record.update(verified=True, clock=source['clock_verification']['source_clock'], rows=len(data),
                      utc_start=data.time.min(), utc_end=data.time.max(), converted=str(converted),
                      output_sha256=meta['sha256'], output_metadata_sha256=file_hash(metadata_path(converted)))
    return records


def early_minutes(records, key):
    info = records[key]
    if not info['verified']:
        return None
    path = Path(info['converted'])
    meta = read_json(metadata_path(path))
    validate_output_metadata(path, meta)
    return pd.read_csv(path, parse_dates=['time']).set_index('time')


def target_coverage(records, symbol, times, interval):
    frames = {}
    out = []
    for when in times:
        if when.year not in frames:
            frames[when.year] = early_minutes(records, f'{symbol}-{when.year}')
        data = frames[when.year]
        available = None
        if data is not None:
            grid = pd.date_range(when, periods=interval, freq='min')
            available = int(grid.isin(data.index).sum())
        out.append({'utc': when, 'expected_minutes': interval, 'verified_available_minutes': available})
    return out


def audit():
    records = archive_years()
    gaps = OUT / 'nasdaq_recovery/missing_nasdaq_hours_utc.txt'
    targets = [pd.Timestamp(line) for line in gaps.read_text(encoding='utf-8').splitlines()
               if line.startswith(('2013-', '2014-'))]
    nasdaq = target_coverage(records, 'NSXUSD', targets, 60)
    gold_early = [pd.Timestamp(f'{day} {hour}') for day, hours in GOLD_TARGETS.items() if day[:4] in ('2014', '2015')
                  for hour in hours]
    gold = target_coverage(records, 'XAUUSD', gold_early, 15)
    result = {'verified_archive_outputs': records, 'nasdaq': nasdaq, 'gold_early': gold,
              'nasdaq_targets': len(nasdaq), 'nasdaq_verified_complete': sum(r['verified_available_minutes'] == 60 for r in nasdaq),
              'gold_early_targets': len(gold), 'gold_early_verified_complete': sum(r['verified_available_minutes'] == 15 for r in gold),
              'note': 'Only hash-bound verified archives were converted. No missing prices were substituted.'}
    path = ROOT / 'coverage.json'
    save_json(path, result)
    WRITE_LEDGER(NASDAQ_ID, 'early-histdata-recovery', f'HTTPS recovered the raw archives. Clock verification and '
                 f'complete-minute screening validated {result["nasdaq_verified_complete"]}/{len(nasdaq)} target hours. '
                 f'{artifact_link(path, "Early archive coverage")}.', ROOT)
    WRITE_LEDGER(GOLD_ID, 'early-histdata-recovery', f'{result["gold_early_verified_complete"]}/{len(gold)} early M15 gaps '
                 f'have full verified HistData minutes. {artifact_link(path, "Early archive coverage")}.', ROOT)
    print({key: value for key, value in result.items() if key.endswith(('targets', 'complete'))}, flush=True)


def gold_research_patch():
    audit_path = ROOT / 'coverage.json'
    archive = read_json(audit_path)['verified_archive_outputs']
    data, _ = m15_input()
    coverage = read_json(COVERAGE)
    missing = pd.DatetimeIndex(coverage['prepared']['M15']['missing_open_utc'])
    patch_rows, decisions = [], []
    for day, times in GOLD_TARGETS.items():
        first = pd.Timestamp(day)
        final = first + pd.Timedelta(days=1)
        wanted = pd.DatetimeIndex([pd.Timestamp(f'{day} {time}') for time in times])
        if not wanted.isin(missing).all():
            raise ValueError(f'{day} targets differ from original coverage')
        if first.year < 2016:
            meta = archive[f'XAUUSD-{first.year}']
            minute = early_minutes(archive, f'XAUUSD-{first.year}').loc[first:final - pd.Timedelta(minutes=1)]
        else:
            minute, meta = histdata_slice('M1', first, final)
        period = minute.resample('15min')
        aggregate = period.agg(BAR_AGG)
        neighboring = data.loc[first:final - pd.Timedelta(minutes=1)].index.intersection(aggregate.dropna().index)
        differences = (data.loc[neighboring, PRICES] - aggregate.loc[neighboring, PRICES]).abs().max(axis=1)
        for when in wanted:
            grid = pd.date_range(when, periods=15, freq='min')
            seen = int(grid.isin(minute.index).sum())
            row = aggregate.loc[when] if seen == 15 else None
            accepted = row is not None and row.high > row.low
            if accepted:
                patch_rows.append((when, row))
            decisions.append({'utc': when, 'minutes': seen, 'used': accepted, 'source': meta,
                              'neighbor_comparable_day_bars': len(neighboring),
                              'mean_daily_neighbor_abs_ohlc_delta_usd': float(differences.mean()),
                              'bid_ohlc': row.to_dict() if accepted else None})
    patch = pd.DataFrame([row.to_dict() for _, row in patch_rows], index=[when for when, _ in patch_rows])
    if patch.empty:
        raise ValueError('No verified gold patch rows')
    return data, coverage, patch, decisions


def gold_diagnostic(deadline):
    parent, coverage, patch, decisions = gold_research_patch()
    out = GOLD / 'targeted_gap_source_diagnostic'
    evidence = out / 'patch_receipt.json'
    original = GOLD / 'two_bar_source_diagnostic' / 'runs' / GOLD_ID / 'summary.json'
    save_json(evidence, {'id': GOLD_ID, 'scope': 'Explicit mixed-feed diagnostic. Original results retained.',
                         'prior_two_bar_summary': str(original), 'prior_two_bar_sha256': file_hash(original),
                         'original_coverage': str(COVERAGE), 'original_coverage_sha256': file_hash(COVERAGE),
                         'previously_seen_test_windows': True, 'target_rows': decisions})
    audit_file = out / 'coverage' / f'{GOLD_ID}.json'
    if not audit_file.is_file():
        child = pd.concat([parent, patch]).sort_index()
        beginning = pd.Timestamp(coverage['coverage_warmup_start_utc'])
        cutoff = pd.Timestamp('2026-01-01')
        folds = schedule('XAUUSD')
        grids = session_grids('XAUUSD', 'M15', beginning, cutoff)
        parent_grid = four_slot_groups(grids[0], 'h')
        h1 = child.resample('h').agg(BAR_AGG).loc[four_slot_groups(child.index, 'h').intersection(parent_grid)]
        h1_grid = (parent_grid, grids[1].floor('h').unique().intersection(parent_grid),
                   grids[2].floor('h').unique().difference(parent_grid), grids[3].floor('h').unique().difference(parent_grid))
        provenance = {'source_description': 'Dukascopy with explicitly enumerated HistData bid replacements',
                      'patch_receipt': str(evidence), 'patch_receipt_sha256': file_hash(evidence)}
        prepared = {
            'M15': store_stream(child, out / 'prepared/XAUUSD_M15_20111102-20251231.csv', provenance,
                                grids, beginning, cutoff, folds, pd.Timedelta(minutes=15), 0),
            'H1': store_stream(h1, out / 'prepared/XAUUSD_H1_20111102-20251231.csv', provenance,
                               h1_grid, beginning, cutoff, folds, pd.Timedelta(hours=1), 120),
        }
        for item in prepared.values():
            path = Path(item['path'])
            save_json(metadata_path(path), {'provider': 'Mixed Dukascopy and verified HistData diagnostic',
                                            'time_basis': 'utc', 'price_basis': 'bid', 'sha256': item['sha256'], 'source': provenance})
        coverage.update(prepared=prepared, diagnostic_only=True, previously_seen_oos=True)
        entry = coverage['entry_session']
        original_signal_gaps = pd.DatetimeIndex(entry['incomplete_signal_due_utc'])
        original_fill_gaps = pd.DatetimeIndex(entry['missing_fill_open_utc'])
        entry['original_incomplete_signal_due_utc'] = entry.pop('incomplete_signal_due_utc')
        entry['original_missing_fill_open_utc'] = entry.pop('missing_fill_open_utc')
        signal_gaps = original_signal_gaps.difference(h1.index + pd.Timedelta(hours=1))
        fill_gaps = original_fill_gaps.difference(child.index)
        entry['incomplete_signal_due_utc'] = signal_gaps.tolist()
        entry['missing_fill_open_utc'] = fill_gaps.tolist()

        def update_counts(counts, begin, end):
            def inside(index):
                return int(index.searchsorted(end) - index.searchsorted(begin))
            counts.update(missing_signal_parent=inside(signal_gaps), missing_executable_open=inside(fill_gaps),
                          incomplete_either=inside(signal_gaps.union(fill_gaps)))

        for year, counts in entry['by_year'].items():
            year = int(year)
            update_counts(counts, pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1))
        for counts, (train, test, finish) in zip(entry['by_fold'], folds):
            update_counts(counts['train'], train, test)
            update_counts(counts['test'], test, finish)
        coverage['parent_bars_dropped']['expected_parents_missing_child'] = len(parent_grid) - len(h1)
        save_json(audit_file, coverage)
    cost_origin = GOLD / 'two_bar_source_diagnostic/cost_screen.json'
    cost_out = out / 'cost_screen.json'
    if not cost_out.exists():
        frozen_costs = read_json(cost_origin)
        frozen_costs['frozen_market_cost_sample'] = str(GOLD / 'session_spreads.json')
        frozen_costs['note'] = 'Market cost percentile uses the original static entry-hour evidence. The new sizing sample uses repaired inputs.'
        save_json(cost_out, frozen_costs)
    args = SimpleNamespace(output=out, stop_starting_at=deadline, screen_only=False,
                           command=shlex.join([sys.executable, *sys.argv]))
    WRITE_LEDGER(GOLD_ID, 'gold-targeted-source-diagnostic', f'{len(patch)}/{len(decisions)} targeted M15 substitutions '
                 f'from verified HistData M1. Previously seen OOS dates. {artifact_link(evidence, "Targeted source evidence")}. '
                 f'Command `{args.command}`.', out)
    versions = {path: file_hash(Path(path)) for path in (*VERSIONS, 'research_gold_adx_inputs.py', 'research_early_archives.py')}
    run_candidate('research_adx_pullback_h1', 'XAUUSD', {}, args, versions,
                  prepare_coverage=lambda *_: read_json(audit_file), write_ledger=WRITE_LEDGER, always_stress=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('audit', 'gold-diagnostic'))
    parser.add_argument('--stop-starting-at', type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.stage == 'audit':
        audit()
    else:
        if args.stop_starting_at is None or args.stop_starting_at.tzinfo is None:
            parser.error('The replay requires a timezone-aware deadline')
        gold_diagnostic(args.stop_starting_at)


if __name__ == '__main__':
    main()
