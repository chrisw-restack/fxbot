"""Sequential EmaFibRetracement screen. Run from repo root with the project venv.

Keys encode fast/slow EMA, fractal N, entry, target (negative for fixed R),
minimum swing in pips, H1 EMA separation and loss cooldown. For this grid
only, cancellation is solely on a bias flip. Skip directly to the first
eligible M5 touch and use the project's risk, fill and exit calculations.
Compare finalists against original strategy callbacks before reporting.
"""
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
import json
import logging
import numpy as np
import pandas as pd
import config
from backtest_engine import BacktestEngine
from data.historical_loader import load_and_merge, bar_close_time
from models import BarEvent, Signal
from utils.research_reporting import metrics
from strategies.ema_fib_retracement import EmaFibRetracementStrategy as Strategy

OUT = Path('output/emafib_20261216')
OUT.mkdir(exist_ok=True, parents=True)
BROKER = 'mt5_icmarkets_utc'
PAIRS = 'EURUSD GBPUSD AUDUSD NZDUSD USDJPY USDCHF'.split()
BASE = (10,20,3,.786,3.,10,.001,10)
GRID = list(product([2,3,4], [.5,.618,.705,.786], [1.,1.618,2.,3.,-2.,-3.]))
CORE = [(10,20,n,e,t,10,.001,10) for n,e,t in GRID]
PERIODS = [(2017,2021),(2021,2023),(2023,2025)]


def params(key):
    fast,slow,n,e,t,minimum,sep,cool = key
    return dict(ema_fast=fast, ema_slow=slow, fractal_n=n, fib_entry=e,
                fib_tp=max(t,1.), use_fib_tp=t>0, min_swing_pips=minimum,
                ema_sep_pct=sep, cooldown_bars=cool, invalidate_swing_on_loss=True,
                blocked_hours=(*range(9), *range(20,24)))


def file(symbol, tf, source):
    root = Path('data/historical') / source
    return str(max(root.glob(f'{symbol}_{tf}_*.csv'), key=lambda p:p.name[-12:]))


class Sample:
    def __init__(self, s, start, end, source=BROKER):
        self.s, self.start, self.end = s, start, end
        self.bars = load_and_merge([file(s,tf,source) for tf in ('H1','D1')],
                                   start=start-timedelta(days=180), end=end)
        m = pd.read_csv(file(s,'M5',source),parse_dates=['time'])
        m = m[(m.time>=start)&(m.time<end)]
        assert m.time.is_monotonic_increasing and m.time.is_unique
        assert m.time.iloc[0] < start+timedelta(days=6) and m.time.iloc[-1]>end-timedelta(days=6)
        self.time = m.time.to_numpy(dtype='datetime64[us]')
        self.o,self.h,self.l,self.c = (m[k].to_numpy() for k in ('open','high','low','close'))
        self.cache = {}

    def bar(self,j):
        return BarEvent(self.s,'M5',self.time[j].item(),float(self.o[j]),float(self.h[j]),
                        float(self.l[j]),float(self.c[j]),0)

    def features(self,key,st=None,ordered=False):
        # Cache only price-derived indicators. Orders cannot affect EMA, ATR or fractals.
        s = self.s
        if st is None:
            st = Strategy(**dict(params(key),blocked_hours=range(24)))
        rows = []
        for b in self.bars:
            st.generate_signal(b)
            if b.timeframe!='H1' or not self.start<bar_close_time(b)<=self.end:
                continue
            f,g = st._h1_ema_fast[s],st._h1_ema_slow[s]
            bias = 1 if f>g else -1
            daily = 1 if st._d1_ema_fast[s]>st._d1_ema_slow[s] else -1
            age = st._h1_counter[s]-min(st._swing_high_bar[s],st._swing_low_bar[s])
            rows.append((bar_close_time(b),bias if bias==daily else 0,
                         9<=b.timestamp.hour<20 and age<=100 and st._d1_atr[s]/config.PIP_SIZE[s]>=50
                         and (not ordered or bias*(st._swing_high_bar[s]-st._swing_low_bar[s])>0),
                         abs(f-g)/g,st._swing_high[s],st._swing_low[s]))
        times,bias,ok,sep,hi,lo = map(np.array,zip(*rows))
        ts = times.astype('datetime64[us]')
        flip = np.r_[np.flatnonzero(np.diff(bias))+1,len(ts)]
        return times,ts,bias,ok,sep,hi,lo,flip,self.time.searchsorted(ts)

    def screen(self,key,stress=False,eligible=None,spread_path=None):
        s = self.s
        if key[:3] not in self.cache:
            self.cache[key[:3]] = self.features(key)
        times,ts,bias,ok,sep,hi,lo,flip,idx = self.cache[key[:3]]
        if eligible is not None:
            ok = ok & eligible
        _,_,_,e,t,minimum,separation,cool = key
        pip = config.PIP_SIZE[s]
        engine = BacktestEngine(rr_ratio=abs(t),spread_pips=1. if stress else config.BACKTEST_SPREAD_PIPS)
        ex = engine.execution
        ex._execution_timeframes[s]='M5'
        spread = ex._spread_price(s) if spread_path is None else spread_path[0]*pip
        ask_h,ask_l = self.h+spread,self.l+spread
        candidates = np.flatnonzero(ok & (bias!=0) & (sep>=separation) &
                        ((hi-lo)/pip>=minimum) & ((hi-lo)*(1-e)/pip>=config.MIN_SL_PIPS-1e-9))
        free,used = 0,None
        for i in candidates:
            if i<free or (hi[i],lo[i])==used:
                continue
            buy = bias[i]>0
            a,z = float(hi[i]),float(lo[i])
            entry = a-e*(a-z) if buy else z+e*(a-z)
            sl = z if buy else a
            tp = (z+t*(a-z) if buy else a-t*(a-z)) if t>0 else None
            stamp = times[i]-timedelta(hours=1)
            direction = 'BUY' if buy else 'SELL'
            sig = Signal(s,direction,'PENDING',entry,sl,Strategy.NAME,stamp,tp,'H1')
            order = engine.risk.process(sig)
            if not order:
                continue
            j = idx[i]
            if spread_path is not None:
                ex._spread_pips = float(spread_path[1][i])
            if j:
                ex._quotes[s] = float(self.c[j-1])
            ticket = ex.place_order(s,direction,'PENDING',entry,order.lot_size,sl,order.take_profit,
                                    Strategy.NAME,'H1',t>0,stamp)
            cancel = flip[flip.searchsorted(i,side='right')]
            stop = idx[cancel] if cancel<len(idx) else len(self.time)
            kind = ex._pending[ticket]['pending_type']
            high,low = (ask_h,ask_l) if buy else (self.h,self.l)
            if kind is None:
                hit = (low[j:stop]<=entry)&(high[j:stop]>=entry)
            else:
                hit = high[j:stop]>=entry if (kind=='STOP')==buy else low[j:stop]<=entry
            if not hit.any():
                ex._pending.pop(ticket)
                free = cancel+1
                continue
            j += hit.argmax()
            if spread_path is not None:
                ex._spread_pips = float(spread_path[0][j])
            closed = ex.check_fills(self.bar(j))
            assert not ex._pending
            while not closed:
                j += 1
                if j>=len(self.time):
                    return ex.get_closed_trades()
                k = min(j+1024,len(self.time))
                hit = ((self.l[j:k]<=sl)|(self.h[j:k]>=order.take_profit) if buy else
                       (ask_h[j:k]>=sl)|(ask_l[j:k]<=order.take_profit))
                if hit.any():
                    j += hit.argmax()
                    if spread_path is not None:
                        ex._spread_pips = float(spread_path[0][j])
                    closed = ex.check_fills(self.bar(j))
                    assert closed
                else:
                    j = k-1
            free = ts.searchsorted(np.datetime64(closed[0]['close_time']))
            if closed[0]['result']=='LOSS':
                used = a,z
                free += max(0,cool-1)
        return ex.get_closed_trades()


def sweep(keys, tag):
    results = {key:[] for key in keys}
    for a,b in PERIODS:
        groups = {key:[] for key in keys}
        for s in PAIRS:
            sample = Sample(s,datetime(a,1,1),datetime(b,1,1))
            for key in keys:
                groups[key].extend(sample.screen(key))
            print(tag,a,s,flush=True)
        for key in keys:
            results[key].append(metrics(groups[key]))
        (OUT/f'{tag}.json').write_text(json.dumps([dict(key=k,periods=v) for k,v in results.items()],indent=2))
    return results


def refinements():
    # First-period leaders shared n=3. Change one filter or EMA pair at a time.
    variants = [(8,21,10,.001,10),(12,26,10,.001,10),(10,20,10,.0005,10),
                (10,20,10,.0015,10),(10,20,30,.001,10),(10,20,50,.001,10),
                (10,20,10,.001,0),(10,20,10,.001,24)]
    return [(f,g,3,e,t,m,sep,c) for f,g,m,sep,c in variants for n,e,t in GRID if n==3]


def verify(sample,key,stress=False,strategy=None,eligible=None):
    """Replay original strategy, engine and callbacks. Skip M5 bars while flat,
    retaining the most recent quote before each signal. No equity statistics."""
    engine = BacktestEngine(rr_ratio=abs(key[4]),spread_pips=1. if stress else config.BACKTEST_SPREAD_PIPS)
    engine.add_strategy(strategy if strategy is not None else Strategy(**params(key)),[sample.s])
    ex = engine.execution
    ex.configure_timeframes([sample.bar(0)])
    j = 0
    ends = sample.time.searchsorted(np.array([bar_close_time(b) for b in sample.bars],dtype='datetime64[us]'))
    for b,k in zip(sample.bars,ends):
        if bar_close_time(b)<=sample.start:
            engine.event_engine.warmup_bar(b)
            continue
        if bar_close_time(b)>sample.end:
            break
        while j<k and (ex._positions or ex._pending):
            engine.process_bar(sample.bar(j))
            j += 1
        j = k
        if k:
            ex._quotes[sample.s] = float(sample.c[k-1])
        engine.process_bar(b)
    while j<len(sample.time) and (ex._positions or ex._pending):
        engine.process_bar(sample.bar(j))
        j += 1
    actual = ex.get_closed_trades()
    expected = sample.screen(key,stress,eligible)
    def signature(t):
        return tuple(t[k] for k in ('open_time','close_time','direction','entry_price','exit_price','net_r'))
    assert list(map(signature,actual))==list(map(signature,expected)), (sample.s,key,len(actual),len(expected))
    return actual,len(ex.get_open_positions())


def select():
    rows = sum([json.loads((OUT/f'{tag}.json').read_text()) for tag in ('core','filters')],[])
    assert all(len(r['periods'])==3 for r in rows)
    def best(rows,n=3):
        return tuple(max(rows,key=lambda r:sum(p['total_r'] for p in r['periods'][:n]))['key'])
    green = [r for r in rows if all(p['total_r']>0 for p in r['periods'])]
    choices = dict(retired=BASE,leader=best(rows),consistent=best(green))
    print(choices,flush=True)
    (OUT/'selection.json').write_text(json.dumps(dict(choices=choices,positive=len(green),
                        expanding=[best(rows,n) for n in (1,2,3)]),indent=2))
    return choices


def validate():
    choices = select()
    keys = list(dict.fromkeys(choices.values()))
    end = datetime(2026,7,15)
    tests = [('broker',BROKER,False),('stress',BROKER,True),('dukascopy','',False)]
    results = []
    for name,source,stress in tests:
        groups = {k:[] for k in keys}
        exposure = {k:0 for k in keys}
        for s in PAIRS:
            sample = Sample(s,datetime(2025,1,1),end,source)
            for key in keys:
                trades,open_count = verify(sample,key,stress)
                groups[key].extend(trades)
                exposure[key] += open_count
            print(name,s,flush=True)
        for key,ts in groups.items():
            results.append(dict(test=name,key=key,metrics=metrics(ts),open_or_pending=exposure[key],
                pairs={s:metrics([t for t in ts if t['symbol']==s]) for s in PAIRS},
                years={y:metrics([t for t in ts if t['close_time'].year==y]) for y in (2025,2026)}))
        (OUT/'validation.json').write_text(json.dumps(results,indent=2))


def followup():
    """Exploratory checks after primary selection. Do not re-rank on recent history."""
    rows = sum([json.loads((OUT/f'{tag}.json').read_text()) for tag in ('core','filters')],[])
    total = lambda row: sum(p['total_r'] for p in row['periods'])
    fib = max((r for r in rows if r['key'][4]>0),key=total)
    floor = max(rows,key=lambda r:min(p['total_r'] for p in r['periods']))
    alt = [tuple(r['key']) for r in (fib,floor)]
    primary = tuple(max(rows,key=total)['key'])
    keys = [BASE,primary,*alt]
    results = []
    for name,source,stress in [('broker',BROKER,False),('stress',BROKER,True),('dukascopy','',False)]:
        groups = {k:[] for k in alt}
        for s in PAIRS:
            sample = Sample(s,datetime(2025,1,1),datetime(2026,7,15),source)
            for key in alt:
                trades,count = verify(sample,key,stress)
                groups[key].extend(trades)
                print(name,s,key[3],count,flush=True)
        for key,ts in groups.items():
            results.append(dict(test=name,key=key,metrics=metrics(ts),
                pairs={s:metrics([t for t in ts if t['symbol']==s]) for s in PAIRS}))
        (OUT/'followup.json').write_text(json.dumps(results,indent=2))
    groups = {k:[] for k in keys}
    for a,b in PERIODS:
        for s in PAIRS:
            sample = Sample(s,datetime(a,1,1),datetime(b,1,1))
            for key in keys:
                groups[key].extend(sample.screen(key))
            print(a,s,flush=True)
    for key,ts in groups.items():
        row = next(r for r in rows if tuple(r['key'])==key)
        assert abs(metrics(ts)['total_r']-total(row))<1e-8
        results.append(dict(test='development',key=key,metrics=metrics(ts),
            pairs={s:metrics([t for t in ts if t['symbol']==s]) for s in PAIRS}))
    (OUT/'followup.json').write_text(json.dumps(results,indent=2))


def historical_control():
    trades = []
    for s in PAIRS:
        sample = Sample(s,datetime(2020,1,1),datetime(2026,1,1))
        trades.extend(sample.screen(BASE))
    print('Historical control',metrics(trades),flush=True)
    (OUT/'control.json').write_text(json.dumps(metrics(trades),indent=2))


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    sweep(CORE,'core')
    sweep(refinements(),'filters')
    validate()
    followup()
    historical_control()
