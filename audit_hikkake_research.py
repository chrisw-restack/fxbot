"""Prepare pre-holdout Dukascopy streams and audit Hikkake research calendars."""

from datetime import date
from hashlib import sha256
from io import StringIO
from itertools import takewhile
from pathlib import Path

import pandas as pd
from pandas.tseries.holiday import GoodFriday, USFederalHolidayCalendar

from audit_strategy_research import MINUTES, PRICES, file_hash, save_json
from strategies.us_cash_calendar import cash_holidays

OUT = Path('output/strategy_research_20261123')
PRIOR = OUT.parent / 'strategy_research_20261120'
HISTORY = Path('data/historical')
HOLDOFF = pd.Timestamp('2026-07-14')
SPLICE = pd.Timestamp('2016-01-01')
BAR_AGG = dict(open='first', high='max', low='min', close='last', volume='sum')


def schedule(symbol):
    anchor = pd.Timestamp('2012-07-10' if symbol == 'USA100' else '2012-01-01')
    return [(anchor.replace(year=anchor.year + 2*i), anchor.replace(year=anchor.year + 2*i + 4),
             anchor.replace(year=anchor.year + 2*i + 6)) for i in range(5)]


def read_quotes(path, tf, stop):
    if stop >= HOLDOFF:
        raise ValueError('The protected July 2026 holdout is closed')
    with path.open(encoding='utf-8-sig') as handle:
        header = next(handle)
        cutoff = stop.strftime('%Y-%m-%d')
        text = header + ''.join(takewhile(lambda line: line[:10] < cutoff, handle))
    source = {'path': str(path), 'raw_prefix_sha256': sha256(text.encode()).hexdigest(),
              'exclusive_cutoff_utc': str(stop)}
    quotes = pd.read_csv(StringIO(text), parse_dates=['time']).set_index('time')
    index = quotes.index
    if (not isinstance(index, pd.DatetimeIndex) or index.tz is not None or index.hasnans
            or not index.is_unique or not index.is_monotonic_increasing
            or (index != index.floor(f'{MINUTES[tf]}min')).any()):
        raise ValueError(f'Invalid UTC candle grid in {path}')
    invalid = (quotes[PRICES].isna().any(axis=1) | (quotes[PRICES] <= 0).any(axis=1)
               | (quotes.high < quotes[['open', 'low', 'close']].max(axis=1))
               | (quotes.low > quotes[['open', 'high', 'close']].min(axis=1)))
    if invalid.any():
        raise ValueError(f'{int(invalid.sum())} invalid OHLC rows in {path}')
    flat = (quotes.high == quotes.low) & (quotes.volume <= 0)
    weekends = index.dayofweek >= 5 if tf == 'D1' else False
    retained = quotes.loc[~(flat | weekends)].copy()
    source.update(raw_rows=len(quotes), zero_volume_flat_rows=int(flat.sum()),
                  first_retained_utc=str(retained.index.min()), last_retained_utc=str(retained.index.max()))
    return retained, source


def local_stream(symbol, tf, beginning, stop, cache):
    key = (symbol, tf)
    if key in cache:
        return cache[key]
    pattern = f'{symbol}_{tf}_*.csv'
    latest_path, = sorted(HISTORY.glob(pattern))
    recent, recent_source = read_quotes(latest_path, tf, stop)
    choices = ('nasdaq_warmup', 'binary_history', 'cfd_chart_history', 'history')
    evaluated = []
    for folder in choices:
        for path in sorted((PRIOR / folder).glob(pattern)):
            try:
                older, old_source = read_quotes(path, tf, SPLICE + pd.Timedelta(days=13))
            except ValueError as error:
                evaluated.append({'path': str(path), 'error': str(error)})
                continue
            shared = older.index.intersection(recent.index)
            difference = (older.loc[shared, PRICES] - recent.loc[shared, PRICES]).abs().max(axis=1)
            tolerance = .10 if symbol == 'USA100' else .01 if symbol == 'XAUUSD' else .001 if symbol == 'USDJPY' else .00001
            spec = {'overlap_rows': len(shared), 'within_price_tolerance': int((difference <= tolerance * 1.001).sum()),
                    'tolerance_in_quote_currency': tolerance,
                    'max_difference': float(difference.max()) if len(shared) else None}
            evaluated.append({**old_source, **spec})
            if older.index.min() >= beginning or older.index.max() < SPLICE - pd.Timedelta(days=4):
                continue
            if folder == 'nasdaq_warmup':
                receipt_path = path.with_name('receipt.json')
                from research_strategy_session import read_json
                receipt = read_json(receipt_path)
                if file_hash(path) != receipt['output_sha256'] or pd.Timestamp(receipt['warmup_cutoff']) >= beginning:
                    raise ValueError('Invalid Nasdaq warmup receipt')
                old_source['warmup_receipt'] = str(receipt_path)
            merged = pd.concat([older[older.index < SPLICE], recent[recent.index >= SPLICE]])
            merged = merged[merged.index >= beginning]
            cache[key] = (merged, {'inputs': [old_source, recent_source], 'splice_utc': str(SPLICE),
                                  'overlap': spec, 'earlier_sources_evaluated': evaluated})
            return cache[key]
    raise ValueError(f'No eligible pre-2016 {symbol} {tf} source. Tried {evaluated}')


def session_grids(symbol, tf, start, stop):
    interval = MINUTES[tf]
    naive_utc = pd.date_range(start, stop, freq=f'{interval}min', inclusive='left')
    ny = naive_utc.tz_localize('UTC').tz_convert('America/New_York')
    ny_dates = ny.tz_localize(None).normalize()
    ny_minute = ny.hour*60 + ny.minute
    dow = ny.dayofweek
    day_open, day_end = {'XAUUSD': (1080, 1020), 'USA100': (1080, 975)}.get(symbol, (1020, 1020))
    weekly = ((dow == 6) & (ny_minute >= day_open)) | ((dow == 4) & (ny_minute < day_end)) | (dow < 4)
    maintenance = (ny_minute >= day_end) & (ny_minute < day_open)
    christmas_or_new_year = ((ny.month == 12) & (ny.day == 25)) | ((ny.month == 1) & (ny.day == 1))
    holiday = christmas_or_new_year & (ny_minute < day_open)
    if symbol in ('XAUUSD', 'USA100'):
        good_friday = GoodFriday.dates(start, stop)
        bank = USFederalHolidayCalendar().holidays(start, stop)
        holiday |= ny_dates.isin(good_friday) & (ny_minute < day_open)
        observed = bank[((bank.month == 12) & (bank.day >= 24)) | ((bank.month == 1) & (bank.day <= 2))]
        holiday |= ny_dates.isin(observed) & (ny_minute < day_open)
        holiday |= ny_dates.isin(bank) & (ny_minute >= 13*60) & (ny_minute < day_end)
    if symbol == 'USA100':
        cash_closed = pd.DatetimeIndex([day for year in range(start.year, stop.year + 1) for day in cash_holidays(year)])
        early_close = ((ny.month == 11) & (ny.day >= 23) & (ny.day <= 29) & (dow == 4)) | (
            (ny.month == 12) & (ny.day == 24) & (dow < 5))
        cash_reference = ((dow < 5) & ~ny_dates.isin(cash_closed) & (ny_minute >= 600) & (ny_minute < 960)
                          & ~(early_close & (ny_minute >= 780)))
    else:
        cash_reference = (dow < 5) & (naive_utc.hour >= 8) & (naive_utc.hour < 16) & ~holiday
    expected = weekly & ~maintenance & ~holiday
    return (naive_utc[expected], naive_utc[cash_reference], naive_utc[~weekly | maintenance],
            naive_utc[weekly & ~maintenance & holiday])


def stream_coverage(observed, grids, start, stop, folds, warmup):
    expected, core, scheduled, holiday = grids
    missing = expected.difference(observed)
    core_missing = core.difference(observed)
    holiday_exclusions = holiday.difference(observed)

    def counts_since(first, last):
        def count(index):
            return int(index.searchsorted(last) - index.searchsorted(first))

        observed_count = count(observed)
        core_count = count(core)
        absent = count(core_missing)
        return {'observed': observed_count, 'expected_open': count(expected), 'missing_open': count(missing),
                'core_expected': core_count, 'core_missing': absent,
                'core_missing_pct': 100 * absent / core_count if core_count else None,
                'scheduled_off_slots': count(scheduled), 'holiday_model_unquoted_slots': count(holiday_exclusions)}

    years = {str(year): counts_since(max(start, pd.Timestamp(date(year, 1, 1))),
                                    min(stop, pd.Timestamp(date(year + 1, 1, 1))))
             for year in range(start.year, (stop - pd.Timedelta(nanoseconds=1)).year + 1)}
    fold_audits = []
    for number, (train, test, cutoff) in enumerate(folds, 1):
        warm = {}
        for label, boundary in (('train', train), ('test', test)):
            complete = observed[observed + warmup['duration'] <= boundary]
            last = complete[-warmup['bars']:] if warmup['bars'] else complete[:0]
            warm[label] = {'required_completed': warmup['bars'], 'available_completed': len(complete),
                           'used_first_utc': str(last[0]) if len(last) else None,
                           'used_last_utc': str(last[-1]) if len(last) else None,
                           **(counts_since(last[0], boundary) if len(last) else {})}
        fold_audits.append({'fold': number, 'train_utc': [str(train), str(test)], 'test_utc': [str(test), str(cutoff)],
                            'warmup': warm, 'train': counts_since(train, test), 'test': counts_since(test, cutoff)})
    return {'first_utc': str(observed.min()), 'last_utc': str(observed.max()), 'by_year': years, 'folds': fold_audits,
            'missing_open_utc': missing.astype(str).tolist(), 'missing_core_utc': core_missing.astype(str).tolist(),
            'holiday_model_unquoted_by_date': {str(day.date()): int(n) for day, n in
                                               pd.Series(holiday_exclusions.normalize()).value_counts().sort_index().items()}}


def audit(family, symbol, cache, output=OUT):
    folds = schedule(symbol)
    start, stop = folds[0][0], folds[-1][-1]
    beginning = start - pd.Timedelta(days=40)
    entry_tf, fill_tf = family.tf_entry, family.tf_fill
    fills, provenance = local_stream(symbol, fill_tf, beginning, stop, cache)
    streams = {fill_tf: (fills, provenance)}
    grids = session_grids(symbol, fill_tf, beginning, stop)
    by_stream = {fill_tf: grids}
    if entry_tf != fill_tf:
        interval = f'{MINUTES[entry_tf]}min'
        if entry_tf == 'D1':
            streams['D1'] = local_stream(symbol, 'D1', beginning, stop, cache)
            by_stream['D1'] = tuple(index.normalize().unique()[index.normalize().unique().dayofweek < 5] for index in grids)
        else:
            parent = fills.resample(interval).agg(BAR_AGG).dropna(subset=PRICES)
            streams[entry_tf] = (parent, {**provenance, 'aggregation': f'{fill_tf} to {entry_tf} UTC OHLCV'})
            by_stream[entry_tf] = tuple(index.floor(interval).unique() for index in grids)

    prepared = {}
    reasons = []
    for tf, (bars, source) in streams.items():
        timeframe = pd.Timedelta(minutes=MINUTES[tf])
        requirements = max(family.strategy(value)[0].warmup_requirements().get(tf, 0) for value in family.grid)
        stats = stream_coverage(bars.index, by_stream[tf], start, stop, folds,
                                {'bars': requirements, 'duration': timeframe})
        for year, counts in stats['by_year'].items():
            if counts['core_missing_pct'] is not None and counts['core_missing_pct'] > 1:
                reasons.append(f'{tf} {year} misses {counts["core_missing_pct"]:.2f}% of the core grid')
        for fold in stats['folds']:
            for role, warm in fold['warmup'].items():
                if warm['available_completed'] < requirements:
                    reasons.append(f'{tf} fold {fold["fold"]} {role} lacks completed warmup bars')
        path = output / 'prepared' / f'{symbol}_{tf}_{bars.index[0]:%Y%m%d}-{bars.index[-1]:%Y%m%d}.csv'
        # Higher-timeframe entries may be generated from different fill streams.
        if 'aggregation' in source:
            path = path.parent / f'from_{fill_tf}' / path.name
        if path not in cache:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix('.csv.part')
            bars.to_csv(temporary, index_label='time')
            temporary.replace(path)
            cache[path] = file_hash(path)
        prepared[tf] = {'path': str(path), 'sha256': cache[path], 'source': source, **stats}

    report = {'candidate_id': family.candidate_id(symbol), 'symbol': symbol, 'entry': entry_tf, 'fill': fill_tf,
              'source_label': 'Dukascopy USA100 proxy for IC Markets USTEC' if symbol == 'USA100' else 'Dukascopy bid',
              'prepared': prepared, 'eligible_for_diagnostic_wf': not reasons, 'reasons': reasons,
              'coverage_warmup_start_utc': str(beginning), 'protected_holdout_utc': str(HOLDOFF),
              'calendar_qualification': ('Current provider hours projected historically. Weekend and maintenance breaks '
                                         'are scheduled. Modeled holiday unquoted slots remain separately visible. '
                                         'Missing open slots require disposition before qualification.'),
              'core_grid': ('10:00–16:00 NY on US cash dates, shortened for modeled early closures' if symbol == 'USA100'
                            else '08:00–16:00 UTC weekdays plus D1/fill checks')}
    save_json(output / 'coverage' / f'{family.candidate_id(symbol)}.json', report)
    return report
