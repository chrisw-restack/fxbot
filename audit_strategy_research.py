"""Verify and assemble local Dukascopy UTC bid bars for the November study."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import pandas as pd
from pandas.tseries.holiday import GoodFriday, USFederalHolidayCalendar

from research_candidates import FAMILIES, UNIVERSE
from strategies.us_cash_calendar import cash_holidays

OUTPUT = Path('output/strategy_research_20261120')
HISTORY = Path('data/historical')
TRAIN_START = pd.Timestamp('2012-01-01')
SPLICE = pd.Timestamp('2016-01-01')
END = pd.Timestamp('2026-01-01')
NASDAQ_TRAIN_START = pd.Timestamp('2012-07-10')
NASDAQ_END = pd.Timestamp('2026-07-10')
MINUTES = {'D1': 1440, 'H4': 240, 'H1': 60, 'M15': 15, 'M5': 5}
PRICES = ['open', 'high', 'low', 'close']


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_suffix(path.suffix + '.part')
    scratch.write_text(json.dumps(data, indent=2, default=str, allow_nan=False) + '\n', encoding='utf-8')
    scratch.replace(path)


def clean(path, timeframe):
    data = pd.read_csv(path, parse_dates=['time']).set_index('time')
    if (not isinstance(data.index, pd.DatetimeIndex) or data.index.tz is not None
            or data.index.hasnans or not data.index.is_unique
            or not data.index.is_monotonic_increasing):
        raise ValueError(f'Expected unique sorted UTC timestamps in {path}')
    if (data.index != data.index.floor(f'{MINUTES[timeframe]}min')).any():
        raise ValueError(f'Off-grid timestamps in {path}')
    if (data[PRICES].isna().any().any() or (data[PRICES] <= 0).any().any()
            or (data.high < data[['open', 'low', 'close']].max(axis=1)).any()
            or (data.low > data[['open', 'high', 'close']].min(axis=1)).any()):
        raise ValueError(f'Invalid OHLC candles in {path}')
    flat_quotes = (data.high == data.low) & (data.volume <= 0)
    weekend_daily = (data.index.dayofweek >= 5) if timeframe == 'D1' else False
    keep = ~(flat_quotes | weekend_daily)
    audit = {'file': str(path), 'sha256': file_hash(path), 'raw_rows': len(data),
             'removed_zero_volume_flats': int(flat_quotes.sum()),
             'removed_total': int((~keep).sum()), 'first_raw': data.index[0], 'last_raw': data.index[-1]}
    return data.loc[keep], audit


def overlap_stats(early, later, symbol):
    common = early.index.intersection(later.index)
    if common.empty:
        return {'joint_bars': 0}
    tick = 0.01 if symbol in ('USA100', 'XAUUSD') else 0.001 if 'JPY' in symbol else 0.00001
    difference = (early.loc[common, PRICES] - later.loc[common, PRICES]).abs().max(axis=1)
    return {'joint_bars': len(common), 'within_tick': int((difference <= tick * 1.001).sum()),
            'max_ohlc_diff': float(difference.max())}


def native(symbol, timeframe, output, start):
    pattern = f'{symbol}_{timeframe}_*.csv'
    recent = sorted(HISTORY.glob(pattern))
    if len(recent) != 1:
        raise ValueError(f'Expected one repository Dukascopy source for {symbol} {timeframe}, found {recent}')
    later, later_info = clean(recent[0], timeframe)
    options = []
    for name in ('nasdaq_warmup', 'binary_history', 'cfd_chart_history', 'history'):
        for path in sorted((output / name).glob(pattern)):
            try:
                earlier, info = clean(path, timeframe)
            except ValueError as exc:
                options.append({'file': str(path), 'error': str(exc)})
                continue
            stats = overlap_stats(earlier, later, symbol)
            if name == 'nasdaq_warmup':
                receipt_path = path.with_name('receipt.json')
                receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
                if receipt['output_sha256'] != info['sha256'] or pd.Timestamp(receipt['warmup_cutoff']) >= start:
                    raise ValueError('Nasdaq price-only warmup receipt or date boundary is invalid')
                info.update(warmup_receipt=str(receipt_path), warmup_receipt_sha256=file_hash(receipt_path))
            options.append({**info, 'overlap': stats})
            if earlier.empty or earlier.index[0] >= start or earlier.index[-1] < SPLICE - pd.Timedelta(days=4):
                continue
            data = pd.concat([earlier[earlier.index < SPLICE], later[later.index >= SPLICE]])
            return data, {'inputs': [info, later_info], 'splice': SPLICE, 'overlap': stats,
                          'evaluated_early_sources': options}
    raise ValueError(f'Missing continuous pre-2016 {symbol} {timeframe} from local sources: {options}')


def regular_hours(index, timeframe, symbol, start, stop):
    """Audit liquid NY hours in addition to inventorying all UTC gaps."""
    if timeframe == 'D1':
        return {}
    size = MINUTES[timeframe]
    if size > 60:
        return {}
    # Audit a common liquid window. Federal holidays and Good Friday are
    # excluded from expected counts, while gaps on those dates remain listed.
    dates = pd.bdate_range(start, stop - pd.Timedelta(days=1))
    if symbol == 'USA100':
        holidays = pd.DatetimeIndex([day for year in range(start.year, stop.year + 1)
                                     for day in cash_holidays(year)])
    else:
        holidays = USFederalHolidayCalendar().holidays(start, stop).union(GoodFriday.dates(start, stop))
    dates = dates.difference(holidays)
    minutes = range(600 if symbol == 'USA100' else 480, 780, size)
    expected = pd.DatetimeIndex([day + pd.Timedelta(minutes=minute) for day in dates for minute in minutes])
    expected = expected.tz_localize('America/New_York').tz_convert('UTC').tz_localize(None)
    missing = expected.difference(index)
    summary = {}
    indiv = {}
    for year in range(start.year, stop.year + 1):
        denominator = int((expected.year == year).sum())
        if not denominator:
            continue
        short = missing[missing.year == year]
        summary[year] = {'expected': denominator, 'missing': len(short), 'missing_pct': len(short) * 100 / denominator}
        for key, count in pd.Series(short).dt.date.value_counts().items():
            indiv[str(key)] = int(count)
    return {'window_ny': '10:00–13:00' if symbol == 'USA100' else '08:00–13:00',
            'by_year': summary, 'missing_by_day_utc': indiv}


def stream_stats(data, timeframe, symbol, start, stop):
    durations = pd.Series(data.index, index=data.index).diff()
    limit = max(pd.Timedelta(hours=1), pd.Timedelta(minutes=2 * MINUTES[timeframe]))
    gaps = durations[durations > limit]
    material = []
    for end, duration in gaps.items():
        gap_start = end - duration
        weekend = any((gap_start + pd.Timedelta(days=i)).dayofweek >= 5
                      for i in range((end.date() - gap_start.date()).days + 1))
        if (not weekend and duration >= pd.Timedelta(hours=3)) or duration > pd.Timedelta(days=4):
            material.append((str(gap_start), str(end), str(duration)))
    years = data.groupby(data.index.year).size()
    return {'first_open_utc': data.index[0], 'last_open_utc': data.index[-1], 'rows': len(data),
            'rows_by_year': years.to_dict(), 'elapsed_gap_max': durations.max(),
            'gaps_gt_limit': len(gaps), 'gap_inventory_limit': str(limit),
            'material_gap_count': len(material), 'material_gap_intervals_utc': material,
            'regular_hours': regular_hours(data.index, timeframe, symbol, start, stop)}


def prepare_one(symbol, timeframe, output, cache, start):
    key = (symbol, timeframe)
    if key not in cache:
        cache[key] = native(symbol, timeframe, output, start)
    return cache[key]


def build_coverage(family, symbol, output, cache):
    start, stop = (NASDAQ_TRAIN_START, NASDAQ_END) if symbol == 'USA100' else (TRAIN_START, END)
    if symbol == 'USA100' and family.number == '04' and family.tf_entry == 'D1':
        start += pd.Timedelta(days=3)
        stop += pd.Timedelta(days=3)
    fill, source = prepare_one(symbol, family.tf_fill, output, cache, start)
    fill_minutes = MINUTES[family.tf_fill]
    entry_minutes = MINUTES[family.tf_entry]
    if entry_minutes == fill_minutes:
        streams = {family.tf_fill: (fill, source)}
    elif family.tf_entry == 'D1':
        daily, daily_source = prepare_one(symbol, 'D1', output, cache, start)
        streams = {'D1': (daily, daily_source), family.tf_fill: (fill, source)}
    else:
        rule = f'{entry_minutes}min'
        aggregate = fill.resample(rule).agg({'open': 'first', 'high': 'max', 'low': 'min',
                                             'close': 'last', 'volume': 'sum'}).dropna(subset=PRICES)
        streams = {family.tf_entry: (aggregate, {**source, 'aggregation': f'{family.tf_fill} to {rule} UTC OHLCV'}),
                   family.tf_fill: (fill, source)}

    strategies = [family.strategy(value)[0] for value in family.grid]
    for timeframe in strategies[0].TIMEFRAMES:
        if timeframe not in streams:
            streams[timeframe] = prepare_one(symbol, timeframe, output, cache, start)

    candidate = family.candidate_id(symbol)
    reasons = []
    prepared = {}
    for timeframe, (data, provenance) in streams.items():
        data = data[data.index < stop]
        stats = stream_stats(data, timeframe, symbol, start, stop)
        warmup = max(getattr(strategy, 'warmup_requirements', dict)().get(timeframe, 0)
                     for strategy in strategies)
        if warmup or timeframe == family.tf_entry:
            prior = int((data.index + pd.Timedelta(minutes=MINUTES[timeframe]) <= start).sum())
            stats.update(first_training_warmup_bars=prior, required_warmup_bars=warmup)
            if prior < warmup:
                reasons.append(f'{timeframe} first training warmup has {prior}/{warmup} completed bars')
        if data.index[0] > start + pd.Timedelta(days=3) or data.index[-1] < stop - pd.Timedelta(days=4):
            reasons.append(f'{timeframe} does not bracket {start.date()} through {stop.date()}')
        for year, counts in stats['regular_hours'].get('by_year', {}).items():
            if counts['missing_pct'] > 1:
                reasons.append(f'{timeframe} misses {counts["missing_pct"]:.2f}% of liquid-hour grid in {year}')
        path = (output / 'audited_history' / f'{candidate}_{timeframe}'
                / f'{symbol}_{timeframe}_{data.index[0]:%Y%m%d}-{data.index[-1]:%Y%m%d}.csv')
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix('.csv.part')
        data.to_csv(temp, index_label='time')
        temp.replace(path)
        prepared[timeframe] = {'path': str(path), 'sha256': file_hash(path), **provenance, **stats}

    opening_next_bar_missing = []
    opening_fill_delays = []
    if family.number == '02':
        entry = streams[family.tf_entry][0].index
        local = entry.tz_localize('UTC').tz_convert('America/New_York')
        open_mask = (local.dayofweek < 5) & (local.hour == 9) & (local.minute == 30) & (entry >= start) & (entry < stop)
        opening = entry[open_mask]
        opening = pd.DatetimeIndex([stamp for stamp, local_time in zip(opening, local[open_mask])
                                    if local_time.date() not in cash_holidays(local_time.year)])
        following = opening + pd.Timedelta(minutes=entry_minutes)
        absent = following.difference(fill.index)
        opening_next_bar_missing = absent.astype(str).tolist()
        for expected in absent:
            offset = fill.index.searchsorted(expected)
            actual = fill.index[offset] if offset < len(fill.index) else None
            opening_fill_delays.append({'expected_open_utc': str(expected), 'next_quote_open_utc': str(actual),
                                        'delay_minutes': (actual - expected).total_seconds() / 60 if actual else None})
            if actual is None or actual.date() != expected.date():
                reasons.append(f'Opening order at {expected} has no remaining fill quote that UTC day')

    weekend_reopens = {}
    if family.number == '14':
        openings = streams[family.tf_entry][0].index.to_series()
        pauses = openings.diff().dt.total_seconds() / 3600
        weekend = openings[(openings >= start) & (openings < stop) & pauses.between(45, 80)
                           & (openings.shift().dt.dayofweek == 4) & openings.dt.dayofweek.isin((6, 0))]
        weekend_reopens = {int(year): int(count) for year, count in weekend.groupby(weekend.dt.year).size().items()}

    fixing_gaps = []
    if family.number in ('15', '16'):
        tokyo = family.number == '16'
        timezone = 'Asia/Tokyo' if tokyo else 'Europe/London'
        first = pd.Timedelta(hours=7, minutes=55) if tokyo else pd.Timedelta(hours=14)
        reference_day = pd.bdate_range(start, stop - pd.Timedelta(days=1))
        begins = (reference_day + first).tz_localize(timezone).tz_convert('UTC').tz_localize(None)
        present = streams[family.tf_entry][0].index
        count = 120 // entry_minutes
        deltas = [pd.Timedelta(minutes=i * entry_minutes) for i in range(count)]
        for day, begin in zip(reference_day, begins):
            required = pd.DatetimeIndex([begin + delta for delta in deltas])
            missing = required.difference(present)
            next_open = begin + pd.Timedelta(hours=2)
            if len(missing) or next_open not in fill.index:
                fixing_gaps.append({'session_date': str(day.date()), 'missing_entry_candles': len(missing),
                                    'scheduled_fill_present': next_open in fill.index})

    return {'candidate_id': candidate, 'symbol': symbol, 'entry': family.tf_entry, 'fill': family.tf_fill,
            'train_start_utc': start.isoformat(), 'oos_end_utc': stop.isoformat(),
            'source': 'Dukascopy bid UTC', 'prepared': prepared, 'eligible': not reasons,
            'reasons': reasons, 'opening_next_bar_missing': opening_next_bar_missing,
            'opening_fill_delays': opening_fill_delays, 'weekend_reopen_candidates_by_year': weekend_reopens,
            'fixing_session_gaps': fixing_gaps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--families', nargs='+', choices=FAMILIES, default=list(FAMILIES))
    parser.add_argument('--symbols', nargs='+', choices=UNIVERSE, default=UNIVERSE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--refresh', action='store_true', help='Reinspect earlier eligible data')
    args = parser.parse_args()
    cache = {}
    for key in args.families:
        family = FAMILIES[key]
        for symbol in args.symbols:
            if symbol not in family.symbols:
                continue
            candidate = family.candidate_id(symbol)
            path = args.output / 'coverage' / f'{candidate}.json'
            if path.exists() and not args.refresh and json.loads(path.read_text(encoding='utf-8'))['eligible']:
                continue
            try:
                report = build_coverage(family, symbol, args.output, cache)
            except ValueError as exc:
                message = re.sub(r'\[\{.+\}\]$', '', str(exc))
                report = {'candidate_id': candidate, 'eligible': False, 'reasons': [message],
                          'detail': str(exc), 'source': 'Dukascopy bid UTC', 'symbol': symbol,
                          'entry': family.tf_entry, 'fill': family.tf_fill}
            save_json(path, report)
            print(candidate, 'eligible' if report['eligible'] else report['reasons'], flush=True)


if __name__ == '__main__':
    main()
