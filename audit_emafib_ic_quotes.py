"""Offline quote audit for the frozen EURUSD order ledger, April to July 2026."""
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from collect_eurusd_ticks import requests
from research_emafib_extended import rollover_units

ROOT = Path('output/emafib_h4_20261217')
LEDGER = ROOT / 'fixed_audit'
SOURCE = Path('EURUSD_quotes_20261218_061546.zip')


def load():
    chunks = []
    with zipfile.ZipFile(SOURCE) as z:
        assert z.testzip() is None
        report = json.loads(z.read('report.json'))
        assert report['symbol'] == 'EURUSD'
        windows = report['windows']
        assert [(w['start'],w['end_exclusive']) for w in windows] == [
            (a.isoformat(),b.isoformat()) for a,b in requests()]
        assert sorted(z.namelist()) == sorted(['report.json']+[w['file'] for w in windows if w['count']])
        for w in reversed(windows):
            if not w['count']:
                continue
            a = np.load(io.BytesIO(z.read(w['file'])),allow_pickle=False)
            assert len(a)==w['count'] and w['start'][:10]>='2026-04-01'
            ms = a['time_msc']
            assert ms.min()>=pd.Timestamp(w['start']).timestamp()*1000
            assert ms.max()<pd.Timestamp(w['end_exclusive']).timestamp()*1000
            assert (a['bid']>0).all() and (a['ask']>0).all() and np.isfinite(a['bid']).all() and np.isfinite(a['ask']).all()
            chunks.append(a)
    t = np.concatenate(chunks)
    assert (np.diff(t['time_msc'])>=0).all()
    # Test raw server offsets against every saved M5 candle, including missing bars.
    times = t['time_msc']
    bins = times//300000
    i = np.r_[0,np.flatnonzero(np.diff(bins))+1]
    bid = t['bid']
    bars = pd.DataFrame(dict(open=bid[i],high=np.maximum.reduceat(bid,i),low=np.minimum.reduceat(bid,i),
                             close=bid[np.r_[i[1:]-1,-1]]),index=pd.to_datetime(bins[i]*300000,unit='ms'))
    ref = pd.read_csv('data/historical/mt5_icmarkets_utc/EURUSD_M5_20160103-20261120.csv',
                      index_col='time',parse_dates=True).loc[:'2026-07-14',list(bars)]
    scores = {}
    for h in range(-4,5):
        compare = ref.reindex(bars.index-pd.Timedelta(hours=h))
        scores[h] = int((np.abs(compare.values-bars.values)<1e-7).all(axis=1).sum())
    assert max(scores,key=scores.get)==3
    t['time_msc'] -= 10800000
    idx = bars.index-pd.Timedelta(hours=3)
    expected = ref.loc['2026-03-31 21:00':'2026-07-14 20:59']
    summary = dict(days=len(chunks),empty=len(windows)-len(chunks),quotes=len(t),
                   first=str(pd.Timestamp(times[0],unit='ms')),last=str(pd.Timestamp(times[-1],unit='ms')),
                   bars=len(idx),matches=scores,missing=len(expected.index.difference(idx)),
                   extra=len(idx.difference(expected.index)),spread_pips_p50_p95_p99=np.round(
                       np.percentile((t['ask']-bid)*10000,[50,95,99]),2).tolist())
    diff = (bars.values != bars.values) | (np.abs(bars.values-ref.reindex(idx).values)>1e-7)
    summary['exceptions'] = sorted(map(str,idx[diff.any(axis=1)].union(idx.symmetric_difference(expected.index))))
    return t,summary


def replay(t):
    orders = json.loads((LEDGER/'orders_rounded_1.json').read_text())
    trades = {str(x['ticket']):x for x in json.loads((LEDGER/'trades_rounded_1.json').read_text())}
    ms = t['time_msc'].copy()
    def at(s):
        return ms.searchsorted(pd.Timestamp(s).value//1000000)
    def stamp(i):
        return pd.Timestamp(ms[i],unit='ms')
    rows = []
    for key,o in orders.items():
        if at(o['time'])==0 or at(o['time'])==len(t):
            continue
        start = at(o['time'])
        stop = at(o['cancel']) if o.get('cancel') else len(t)
        side = 1 if o['direction']=='BUY' else -1
        q = t['ask' if side==1 else 'bid']
        x = t['bid' if side==1 else 'ask']
        sign = side if o['kind']=='STOP' else -side
        hit = sign*(q[start:stop]-o['entry_price'])>=0
        base = trades.get(key)
        r = dict(ticket=key,baseline=base and base['net_r'],outcome='unfilled')
        rows.append(r)
        if not hit.any():
            continue
        j = start+int(hit.argmax())
        r.update(entry=str(stamp(j)),entry_quote=q[j],spread=round((t['ask'][j]-t['bid'][j])*10000,2))
        end = (side*(x[j:]-o['sl'])<=0)|(side*(x[j:]-o['tp'])>=0)
        if not end.any():
            r.update(outcome='open')
            continue
        k = j+int(end.argmax())
        units = rollover_units(stamp(j),stamp(k))
        # First executable quote proxy, same commission and stress assumptions.
        lots = o['lot_size']
        cost = (7+4+5*units)*lots
        pnl = side*(x[k]-q[j])*100000*lots-cost
        risk = abs(q[j]-o['sl'])*100000*lots
        r.update(exit=str(stamp(k)),exit_quote=x[k],outcome='win' if pnl>0 else 'loss',
                 pnl=pnl,net_r=pnl/risk,budget_r=pnl/o['risk_budget'],units=units)
    return rows


if __name__=='__main__':
    ticks, summary = load()
    valid = ticks['ask']>=ticks['bid']
    summary['crossed'] = int((~valid).sum())
    rows = replay(ticks[valid])
    assert rows == replay(ticks)
    summary.update(rows=rows)
    print(summary['exceptions'])
    for field in ['baseline','net_r']:
        print(field,sum(r.get(field) or 0 for r in rows))
    (ROOT/'quote_audit.json').write_text(json.dumps(summary,indent=2))
