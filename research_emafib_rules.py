"""One-worker, fixed-parameter EmaFib entry-rule comparisons. No MT5 connection."""
from datetime import datetime
from itertools import combinations
import json
import logging
from pathlib import Path

import numpy as np

from research_emafib_sweep import (
    BASE, BROKER, PAIRS, PERIODS, Sample, Strategy, bar_close_time, config,
    metrics, params, verify,
)

OUT = Path('output/emafib_rules_20261216')
WINNER = (10, 20, 3, .705, -3., 10, .001, 0)
KEYS = {'fixed3R': WINNER, 'retired': BASE}
RULES = ('ordered', 'fresh', 'break')
CASES = [combo for size in range(4) for combo in combinations(RULES, size)]
BLOCKS = [(str(a), datetime(a, 1, 1), datetime(b, 1, 1)) for a, b in PERIODS]
BLOCKS.append(('2025', datetime(2025, 1, 1), datetime(2026, 7, 15)))


def pivots(values, closes, n):
    """For highs, or negated lows, return last confirmed index and break flag."""
    window = np.lib.stride_tricks.sliding_window_view(values, 2*n+1)
    tops = np.flatnonzero((window[:, n] > window[:, :n].max(axis=1)) &
                          (window[:, n] > window[:, n+1:].max(axis=1))) + n
    now = np.arange(len(values))
    if not len(tops):
        return np.full(len(values), -1), np.zeros(len(values), dtype=bool)
    number = np.searchsorted(tops+n, now, side='right')-1
    broken = np.zeros(len(tops), dtype=bool)
    for k, (prev, cur) in enumerate(zip(tops, tops[1:]), 1):
        # No later than the new extreme. A wick alone does not qualify.
        broken[k] = np.any(closes[prev+n:cur+1] > values[prev])
    return np.where(number >= 0, tops[number], -1), (number >= 1) & broken[number]


def structure(sample, key):
    sample.cache[key[:3]] = sample.features(key)
    times, _, bias, _, _, high, low, _, idx = sample.cache[key[:3]]
    hours = [b for b in sample.bars if b.timeframe == 'H1']
    h, l, c = (np.array([getattr(b, k) for b in hours]) for k in ('high','low','close'))
    i = np.flatnonzero([sample.start < bar_close_time(b) <= sample.end for b in hours])
    assert all(times[j] == bar_close_time(hours[k]) for j, k in enumerate(i))
    hi, up = pivots(h, c, key[2])
    lo, down = pivots(-l, -c, key[2])
    a, z = hi[i], lo[i]
    assert np.all(a >= 0) and np.all(z >= 0)
    assert np.array_equal(h[a], high) and np.array_equal(l[z], low)
    buy = bias > 0
    # Include the confirmation bars and the signal bar. Exclude the extreme
    # candle because the H1 high/low sequence within that candle is unknown.
    lows = np.array([l[p+1:j+1].min() for p, j in zip(a, i)])
    highs = np.array([h[p+1:j+1].max() for p, j in zip(z, i)])
    return dict(ordered=np.where(buy, z < a, a < z), **{'break': np.where(buy, up[i], down[i])},
                lows=lows, highs=highs, buy=buy, high=high, low=low, idx=idx)


def masks(sample, state, key, stress):
    spread = (1. if stress else config.BACKTEST_SPREAD_PIPS[sample.s])*config.PIP_SIZE[sample.s]
    high, low, buy, idx = (state[k] for k in ('high', 'low', 'buy', 'idx'))
    entry = np.where(buy, high-key[3]*(high-low), low+key[3]*(high-low))
    quote = sample.c[idx-1]
    fresh = (idx > 0) & np.where(buy, (state['lows']+spread > entry) & (quote+spread > entry),
                                   (state['highs'] < entry) & (quote < entry))
    flags = dict(state, fresh=fresh)
    return {'+'.join(case) or 'base': np.logical_and.reduce([flags[k] for k in case])
            if case else None for case in CASES}


def run():
    OUT.mkdir(exist_ok=True, parents=True)
    rows = []
    for feed, source in [('broker', BROKER), ('dukascopy', '')]:
        for label, start, end in BLOCKS:
            grouped = {}
            for symbol in PAIRS:
                sample = Sample(symbol, start, end, source)
                state = structure(sample, WINNER)
                for stress in ([False, True] if feed == 'broker' else [False]):
                    for name, key in KEYS.items():
                        for rule, mask in masks(sample, state, key, stress).items():
                            group = ('stress' if stress else feed, name, rule)
                            grouped.setdefault(group, []).extend(sample.screen(key, stress, mask))
                print(feed, label, symbol, flush=True)
            for (tag, name, rule), trades in grouped.items():
                rows.append(dict(feed=tag, period=label, setting=name, rule=rule,
                                 metrics=metrics(trades),
                                 pairs={s:metrics([t for t in trades if t['symbol']==s]) for s in PAIRS},
                                 trades=[{k:t[k] for k in ('symbol','ticket','close_time','net_r')}
                                         for t in trades]))
            (OUT/'blocks.json').write_text(json.dumps(rows, default=str))
    return rows




class CheckedRules(Strategy):
    """Independent per-bar rule check for single-pair callback replays."""
    def __init__(self, sample, key, case, stress):
        super().__init__(**params(key))
        self.sample, self.case = sample, case
        self.hours = []
        self.previous = {}
        self.spread = (1. if stress else config.BACKTEST_SPREAD_PIPS[sample.s])*config.PIP_SIZE[sample.s]

    def generate_signal(self, event):
        s = event.symbol
        if event.timeframe != 'H1':
            return super().generate_signal(event)
        self.hours.append(event)
        old = [d.get(s, 0) for d in (self._swing_high_bar, self._swing_low_bar)]
        signal = super().generate_signal(event)
        a, z = self._swing_high_bar[s], self._swing_low_bar[s]
        for side, before, after in zip(('BUY','SELL'), old, (a,z)):
            if before != after:
                self.previous[side] = before
        if signal is None or signal.direction == 'CANCEL':
            return signal
        buy = signal.direction == 'BUY'
        extreme = a if buy else z
        allowed = 'ordered' not in self.case or (z < a if buy else a < z)
        if 'break' in self.case:
            prev = self.previous.get(signal.direction)
            candles = self.hours[prev+self.fractal_n-1:extreme] if prev else []
            allowed &= any((b.close > self.hours[prev-1].high if buy else
                            b.close < self.hours[prev-1].low) for b in candles)
        if 'fresh' in self.case:
            j = self.sample.time.searchsorted(np.datetime64(bar_close_time(event)))
            entry = signal.entry_price
            allowed &= j > 0 and (self.sample.c[j-1]+self.spread > entry if buy
                                  else self.sample.c[j-1] < entry)
            allowed &= all((b.low+self.spread > entry if buy else b.high < entry)
                           for b in self.hours[extreme:])
        if allowed:
            return signal
        self.notify_proposal_rejected(signal)
        return None


def audit():
    checks = []
    for symbol, key, stress in [('EURUSD', WINNER, False), ('USDJPY', BASE, True)]:
        sample = Sample(symbol, BLOCKS[-1][1], BLOCKS[-1][2])
        state = structure(sample, key)
        filters = masks(sample, state, key, stress)
        for case in CASES:
            name = '+'.join(case) or 'base'
            strategy = CheckedRules(sample, key, case, stress)
            trades, exposure = verify(sample, key, stress, strategy, filters[name])
            checks.append(dict(symbol=symbol, rule=name, stress=stress, trades=len(trades),
                               exposure=exposure))
            print('verified', symbol, name, len(trades), flush=True)
    (OUT/'checks.json').write_text(json.dumps(checks, indent=2))


def summarize(rows):
    result = []
    for feed in ('broker', 'stress', 'dukascopy'):
        for name in KEYS:
            for case in CASES:
                rule = '+'.join(case) or 'base'
                blocks = [r for r in rows if (r['feed'],r['setting'],r['rule']) == (feed,name,rule)]
                assert [r['period'] for r in blocks] == [b[0] for b in BLOCKS]
                def combine(group):
                    return metrics([t for r in group for t in r['trades']])
                dev, recent = combine(blocks[:3]), combine(blocks[3:])
                result.append(dict(feed=feed, setting=name, rule=rule,
                                   development=dev, recent=recent, all_periods=combine(blocks),
                                   retention=recent['expectancy']/dev['expectancy']
                                   if dev['expectancy'] > 0 and recent['trades'] else None,
                                   periods=[r['metrics']['total_r'] for r in blocks]))
    (OUT/'summary.json').write_text(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    summarize(run())
    audit()
