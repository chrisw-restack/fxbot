"""Single-worker symbol diagnostics and EURUSD sensitivity. Run after research_emafib_rules.py."""
from datetime import datetime
from itertools import product
import json
import logging

from research_emafib_rules import (
    BLOCKS, BROKER, KEYS, OUT, PAIRS, WINNER, CheckedRules, Sample, masks,
    metrics, structure, verify,
)

FEEDS = ('broker', 'stress', 'dukascopy')
CUTOFF = BLOCKS[-1][2]


def pair_summary(rows):
    results = []
    selections = []
    for name, rule in dict.fromkeys((r['setting'], r['rule']) for r in rows):
        data = {}
        for feed in FEEDS:
            blocks = [r for r in rows if (r['feed'], r['setting'], r['rule']) == (feed, name, rule)]
            assert [b['period'] for b in blocks] == [p[0] for p in BLOCKS]
            for symbol in PAIRS:
                parts = [[t for t in b['trades'] if t['symbol'] == symbol] for b in blocks]
                data[feed, symbol] = parts
                trades = sum(parts, [])
                results.append(dict(setting=name, rule=rule, feed=feed, symbol=symbol,
                                    total=metrics(trades), blocks=[metrics(p) for p in parts],
                                    annual={y:metrics([t for t in trades if t['close_time'][:4] == str(y)])
                                            for y in range(2017, 2027)}))
        for method in ('total', 'positive_blocks'):
            chosen = []
            for n in range(1, len(BLOCKS)):
                past = {s:[metrics(p)['total_r'] for p in data['broker', s][:n]] for s in PAIRS}
                eligible = [s for s in PAIRS if method == 'total' or min(past[s]) > 0]
                pick = max(eligible, key=lambda s: sum(past[s]), default=None)
                chosen.append(dict(start=BLOCKS[n][0], symbol=pick,
                                   train_r=sum(past[pick]) if pick else None,
                                   test={f:metrics(data[f, pick][n] if pick else []) for f in FEEDS}))
            selections.append(dict(setting=name, rule=rule, method=method, folds=chosen))
    return dict(pairs=results, selections=selections)


def continuous():
    results = []
    for source, end in [(BROKER, datetime(2026, 9, 18)), ('', datetime(2026, 11, 20))]:
        sample = Sample('EURUSD', datetime(2017, 1, 1), end, source)
        state = structure(sample, WINNER)
        for stress in ([False, True] if source else [False]):
            feed = 'stress' if stress else ('broker' if source else 'dukascopy')
            cases = [(name, rule, key) for name, key in KEYS.items() for rule in ('ordered', 'fresh')]
            cases.extend(('grid', rule, (*WINNER[:3], entry, -target, *WINNER[5:]))
                         for rule, entry, target in product(('fresh', 'ordered'),
                             (.618, .66, .705, .75, .786), (2, 2.5, 3, 3.5, 4)))
            old = KEYS['retired']
            cases.extend(('fib_grid', 'ordered', (*old[:3], entry, target, *old[5:]))
                         for entry, target in product((.705, .75, .765, .786, .80), (2, 2.5, 3, 3.5, 4)))
            for name, rule, key in cases:
                mask = masks(sample, state, key, stress)[rule]
                exposure = None
                if name in KEYS and feed == 'broker':
                    trades, exposure = verify(sample, key, stress, CheckedRules(sample, key, (rule,), stress), mask)
                else:
                    trades = sample.screen(key, stress, mask)
                original = [t for t in trades if t['close_time'] <= CUTOFF]
                extra = [t for t in trades if t['close_time'] > CUTOFF]
                results.append(dict(feed=feed, setting=name, rule=rule, key=key, end_exclusive=str(end),
                                    original=metrics(original), extra=metrics(extra), full=metrics(trades),
                                    extra_entries=metrics([t for t in extra if t['open_time'] >= CUTOFF]),
                                    checked_end_exposure=exposure,
                                    blocks=[metrics([t for t in original if a < t['close_time'] <= b])
                                            for _, a, b in BLOCKS]))
            print(feed, 'complete', flush=True)
            (OUT/'eurusd_continuous.json').write_text(json.dumps(results, indent=2))


def joint_selection():
    """Select the pair and parameters together using completed IC Markets blocks."""
    eur = json.loads((OUT/'eurusd_continuous.json').read_text())
    rows = [dict(symbol='EURUSD', setting=r['setting'], key=r['key'], blocks=r['blocks'])
            for r in eur if r['feed']=='broker' and r['rule']=='ordered' and r['setting'] in ('grid','fib_grid')]
    templates = rows.copy()
    for symbol in PAIRS[1:]:
        sample = Sample(symbol, BLOCKS[0][1], CUTOFF)
        state = structure(sample, WINNER)
        for template in templates:
            trades = sample.screen(tuple(template['key']), False, state['ordered'])
            rows.append(dict(symbol=symbol, setting=template['setting'], key=template['key'],
                             blocks=[metrics([t for t in trades if a < t['close_time'] <= b])
                                     for _, a, b in BLOCKS]))
        print(symbol, 'complete', flush=True)
    picks = []
    for family in ('grid','fib_grid','both'):
        group = [r for r in rows if family=='both' or r['setting']==family]
        for n in range(1, len(BLOCKS)):
            def score(r):
                return sum(p['total_r'] for p in r['blocks'][:n])
            best = max(group, key=score)
            picks.append(dict(family=family, start=BLOCKS[n][0], symbol=best['symbol'],
                              key=best['key'], train_r=score(best), test=best['blocks'][n]))
    (OUT/'joint.json').write_text(json.dumps(dict(rows=rows, selections=picks), indent=2))
    flat_tests()


def flat_tests():
    """A new selection cannot inherit a trade opened before the decision."""
    path = OUT/'joint.json'
    report = json.loads(path.read_text())
    cache = {}
    for pick in report['selections']:
        key = tuple(pick['key'])
        identity = pick['symbol'], pick['start'], key
        if identity not in cache:
            _, start, end = next(b for b in BLOCKS if b[0] == pick['start'])
            sample = Sample(pick['symbol'], start, end)
            mask = structure(sample, key)['ordered']
            trades, exposure = verify(sample, key, False, CheckedRules(sample, key, ('ordered',), False), mask)
            cache[identity] = dict(metrics=metrics(trades), end_exposure=exposure)
        pick['flat_test'] = cache[identity]
    path.write_text(json.dumps(report, indent=2))


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    report = pair_summary(json.loads((OUT/'blocks.json').read_text()))
    (OUT/'symbols.json').write_text(json.dumps(report, indent=2))
    continuous()
    joint_selection()
