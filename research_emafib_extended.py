"""Frozen EmaFib checks, then separate historical research. Single worker, UTC."""
from datetime import datetime, timedelta, timezone
import json
from zoneinfo import ZoneInfo
import logging
from pathlib import Path
import numpy as np
import pandas as pd

from data.histdata_provenance import file_hash, validate_frame, write_json
from research_emafib_rules import CheckedRules, structure, verify, metrics, Sample, BROKER
from research_emafib_sweep import file, config

from backtest_engine import BacktestEngine
from data.historical_loader import load_csv, bar_close_time
from models import BarEvent
from research_emafib_sweep import Strategy, params
from data.histdata_provenance import metadata_path, validate_output_metadata

ROOT = Path('output/emafib_extended')
OLD = Path('output/strategy_research_20261120/binary_history')
STAGE = ROOT/'verified_duk'
PAIRS = ('EURUSD', 'USDJPY')
FIB = (10,20,3,.8,4.,10,.001,10)
FIXED = (10,20,3,.705,-4.,10,.001,0)
EARLY = (datetime(2012,4,1),datetime(2017,1,1))
MODERN = (datetime(2017,1,1),datetime(2026,7,15))


def stage():
    STAGE.mkdir(parents=True, exist_ok=True)
    manifest = []
    for s in PAIRS:
        for tf in ('M5','H1','D1'):
            old, = OLD.glob(f'{s}_{tf}_*.csv')
            new = Path(file(s,tf,''))
            frames = [pd.read_csv(p, parse_dates=['time']) for p in (old,new)]
            for df in frames:
                validate_frame(df, s+tf)
            a,b = [d.set_index('time').close for d in frames]
            overlap = a.index.intersection(b.index)
            same = int(((a[overlap]-b[overlap]).abs()<1e-6).sum())
            assert same/len(overlap) > .99
            df = pd.concat([frames[0][frames[0].time < b.index.min()],frames[1]],ignore_index=True)
            df = df[df.time < EARLY[1]]
            validate_frame(df, s+tf)
            dest = STAGE/f'{s}_{tf}_{df.time.min():%Y%m%d}-{df.time.max():%Y%m%d}.csv'
            df.to_csv(dest,index=False)
            manifest.append(dict(path=str(dest),sha256=file_hash(dest),sources={str(p):file_hash(p) for p in (old,new)},
                                 matched=same,overlap=len(overlap),rows=len(df),max_gap=str(df.time.diff().max())))
    write_json(ROOT/'inputs.json',manifest)


def frozen():
    results = []
    for s in PAIRS:
        sample = Sample(s,*EARLY,STAGE.resolve())
        state = structure(sample,FIXED)
        for key in (FIB,FIXED):
            for stress in (False,True):
                ts, exposure = verify(sample,key,stress,CheckedRules(sample,key,('ordered',),stress),state['ordered'])
                results.append(dict(symbol=s,key=key,stress=stress,metrics=metrics(ts),exposure=exposure,trades=ts))
                print(s,key[3],stress,metrics(ts),flush=True)
                write_json(ROOT/'frozen.json',results)



def sweep():
    rows = []
    for symbol in PAIRS:
        for label, period, source in [('modern',MODERN,BROKER),('early',EARLY,STAGE.resolve()),
                                       ('modern_duk',MODERN,'')]:
            sample = Sample(symbol,*period,source)
            mask = structure(sample,FIXED)['ordered']
            for entry in (.705,.75,.786,.79,.8,.81,.82,.83,.85,.886):
                for tp in (2.5,3,3.5,4,4.5,5,5.5,6):
                    key = (*FIB[:3],entry,tp,*FIB[5:])
                    trades = sample.screen(key,False,mask)
                    rows.append(dict(symbol=symbol,period=label,entry=entry,tp=tp,
                                     metrics=metrics(trades),years={y:metrics([t for t in trades if t['close_time'].year==y])
                                     for y in range(period[0].year,period[1].year+1)}))
            print(symbol,label,flush=True)
            write_json(ROOT/'grid.json',rows)


NY = ZoneInfo('America/New_York')
PEAK = dict(EURUSD=(*FIB[:4],5.5,*FIB[5:]),USDJPY=(*FIB[:3],.886,5.,*FIB[5:]))


class Alternate(Strategy):
    """Reuse the original EMA and fractal logic with completed source bars."""
    def __init__(self,key,bias,entry):
        super().__init__(**params(key))
        self.bias, self.entry = bias,entry
        self.TIMEFRAMES = list(dict.fromkeys([entry,bias,'D1']))

    def _bias_ema(self,s,b):
        # Keep the inherited true-range window exclusively on completed D1 bars.
        self._d1_bar_count[s] += 1
        for period,emas,sums in (
            (self.ema_fast,self._d1_ema_fast,self._d1_sma_sum_fast),
            (self.ema_slow,self._d1_ema_slow,self._d1_sma_sum_slow),
        ):
            emas[s],sums[s] = self._update_ema(b.close,emas[s],self._d1_bar_count[s],sums[s],period)

    def _daily_range(self,s,b):
        prev = self._d1_prev_close[s]
        tr = b.high-b.low
        if prev is not None:
            tr = max(tr,abs(b.high-prev),abs(b.low-prev))
        self._d1_prev_close[s] = b.close
        window = self._d1_tr_window[s]
        window.append(tr)
        if len(window)==self.d1_atr_period:
            self._d1_atr[s] = sum(window)/self.d1_atr_period

    def generate_signal(self,b):
        s = b.symbol
        self._init_symbol(s)
        if b.timeframe == self.bias:
            self._bias_ema(s,b)
        if b.timeframe == 'D1':
            self._daily_range(s,b)
        elif b.timeframe == self.entry:
            signal = self._process_h1(s,b)
            self._h1_close_times[s][-1] = bar_close_time(b)
            if signal and signal.direction != 'CANCEL':
                a,z = self._swing_high_bar[s], self._swing_low_bar[s]
                if not (a>z if signal.direction=='BUY' else z>a):
                    self.notify_proposal_rejected(signal)
                    return None
            return signal


def bars_for(sample,bias,entry,source):
    if (bias,entry)==('D1','H1'):
        return sample.bars
    bars = [b for b in sample.bars if b.timeframe in ('D1',entry)]
    extra = 'H4' if bias=='H4' else 'M15'
    more = load_csv(file(sample.s,extra,source),start=sample.start-timedelta(days=180),end=sample.end)
    if entry=='M30':
        merged = []
        for a,b in zip(more,more[1:]):
            if a.timestamp.minute in (0,30) and bar_close_time(a)==b.timestamp:
                merged.append(BarEvent(sample.s,'M30',a.timestamp,a.open,max(a.high,b.high),
                                       min(a.low,b.low),b.close,a.volume+b.volume))
        more = merged
    assert more[0].timestamp < sample.start-timedelta(days=150)
    assert more[-1].timestamp > sample.end-timedelta(days=5)
    return sorted(bars+more,key=lambda b:(bar_close_time(b),b.timeframe!=entry,b.timeframe=='D1'))


def spread_schedule(dt,base):
    # Hypothetical widened spread around the NY rollover and outside Europe/US hours.
    local = dt.replace(tzinfo=timezone.utc).astimezone(NY)
    if 16*60+45 <= local.hour*60+local.minute < 17*60+15:
        return 3.
    return max(base,.4 if 7<=dt.hour<20 else 1.)


def rollover_units(start,end):
    local = start.replace(tzinfo=timezone.utc).astimezone(NY)
    close = end.replace(tzinfo=timezone.utc).astimezone(NY)
    mark = local.replace(hour=17,minute=0,second=0,microsecond=0)
    units = 0
    while mark < close:
        if mark >= local and mark.weekday()<5:
            units += 3 if mark.weekday()==2 else 1
        mark += timedelta(days=1)
    return units


def replay(sample,bars,key,bias='D1',entry='H1',variable=False,strategy=None,engine=None):
    s = sample.s
    base = config.BACKTEST_SPREAD_PIPS[s]
    if engine is None:
        engine = BacktestEngine(rr_ratio=abs(key[4]),spread_pips=base)
    engine.add_strategy(strategy if strategy is not None else Alternate(key,bias,entry),[s])
    ex = engine.execution
    ex.configure_timeframes([sample.bar(0)])
    j = 0
    times = [bar_close_time(b) for b in bars]
    ends = sample.time.searchsorted(np.array(times,dtype='datetime64[us]'))
    for b,dt,k in zip(bars,times,ends):
        if dt<=sample.start:
            engine.event_engine.warmup_bar(b)
            continue
        if dt>sample.end:
            break
        while j<k and (ex._positions or ex._pending):
            m = sample.bar(j)
            if variable:
                ex._spread_pips = spread_schedule(m.timestamp,base)
            engine.process_bar(m)
            j += 1
        j = k
        if k:
            ex._quotes[s] = float(sample.c[k-1])
        if variable:
            ex._spread_pips = spread_schedule(dt,base)
        engine.process_bar(b)
    while j<len(sample.time) and (ex._positions or ex._pending):
        m = sample.bar(j)
        if variable:
            ex._spread_pips = spread_schedule(m.timestamp,base)
        engine.process_bar(m)
        j += 1
    return ex.get_closed_trades(),len(ex.get_open_positions())


def cost_summary(ts):
    rows = []
    for t in ts:
        risk_pips = abs(t['entry_price']-t['sl'])/config.PIP_SIZE[t['symbol']]
        units = rollover_units(t['open_time'],t['close_time'])
        rows.append((t,risk_pips,units))
    result = dict(units=sum(u for _,_,u in rows),max_units=max((u for _,_,u in rows),default=0))
    for name,slip,swap in [('spread',0,0),('slip',.4,0),('combined',.4,.5),('severe',1.,1.)]:
        result[name] = metrics([dict(t,net_r=t['net_r']-(slip+swap*u)/risk) for t,risk,u in rows])
    return result


def scenarios():
    results = []
    for s in PAIRS:
        for label,period,source in [('modern',MODERN,BROKER),('early',EARLY,STAGE.resolve())]:
            sample = Sample(s,*period,source)
            for bias,entry in [('D1','H1'),('H4','H1'),('D1','M30'),('D1','M15')]:
                if label=='early' and (bias,entry)!=('D1','H1'):
                    continue
                bars = bars_for(sample,bias,entry,source)
                for key in (FIB,FIXED,PEAK[s]):
                    if key==PEAK[s] and (bias,entry)!=('D1','H1'):
                        continue
                    for variable in ([False,True] if (bias,entry)==('D1','H1') else [False]):
                        trades,exposure = replay(sample,bars,key,bias,entry,variable)
                        results.append(dict(symbol=s,period=label,bias=bias,entry=entry,key=key,
                                            variable=variable,metrics=metrics(trades),exposure=exposure,
                                            costs=cost_summary(trades),trades=trades))
                        print(s,label,bias,entry,key[3:5],variable,len(trades),round(metrics(trades)['total_r'],2),flush=True)
                        write_json(ROOT/'scenarios.json',results)


def checked_histdata(symbol):
    """Select the long file explicitly and check its M5 hash before direct reading."""
    import shutil
    folder = ROOT/'histdata_modern'/symbol
    folder.mkdir(parents=True,exist_ok=True)
    for tf in ('D1','H4','H1','M5'):
        path, = Path('data/historical/histdata').glob(f'{symbol}_{tf}_20160103-*.csv')
        validate_output_metadata(path,json.loads(metadata_path(path).read_text()))
        dest = folder/path.name
        shutil.copyfile(path,dest)
        shutil.copyfile(metadata_path(path),metadata_path(dest))
        validate_output_metadata(dest,json.loads(metadata_path(dest).read_text()))
    return folder.resolve()


def cross_checks():
    rows = []
    for s in PAIRS:
        sample = Sample(s,*MODERN,checked_histdata(s))
        mask = structure(sample,FIXED)['ordered']
        for key in (FIXED,FIB,PEAK[s]):
            ts = sample.screen(key,False,mask)
            rows.append(dict(symbol=s,source='HistData',period='modern',key=key,metrics=metrics(ts)))
            print(s,'HistData',key[3:5],metrics(ts)['total_r'],flush=True)
        for label,period,source in [('early',EARLY,STAGE.resolve()),('modern',MODERN,'')]:
            sample = Sample(s,*period,source)
            if label=='early':
                h = pd.read_csv(file(s,'H1',source),parse_dates=['time']).set_index('time')
                df = h.resample('4h').agg(dict(open='first',high='max',low='min',close='last',volume='sum')).dropna()
                df.to_csv(STAGE/f'{s}_H4_20111002-20161230.csv')
            bars = bars_for(sample,'H4','H1',source)
            ts,exp = replay(sample,bars,FIXED,'H4','H1')
            rows.append(dict(symbol=s,source='Dukascopy',period=label,key=FIXED,bias='H4',metrics=metrics(ts),exposure=exp))
            print(s,label,'H4',metrics(ts)['total_r'],flush=True)
        write_json(ROOT/'cross_checks.json',rows)


def selection():
    """Choose by previous closed net R, then restart flat for the next block."""
    grid = json.loads((ROOT/'grid.json').read_text())
    rows = []
    for s in PAIRS:
        candidates = [r for r in grid if r['period']=='modern' and r['symbol']==s]
        for year in (2021,2023,2025):
            def score(r):
                return sum(m['total_r'] for y,m in r['years'].items() if int(y)<year)
            winner = max(candidates,key=score)
            key = (*FIB[:3],winner['entry'],winner['tp'],*FIB[5:])
            sample = Sample(s,datetime(year,1,1),min(MODERN[1],datetime(year+2,1,1)),BROKER)
            bars = sample.bars
            for variable in (False,True):
                ts,exp = replay(sample,bars,key,variable=variable)
                costs = cost_summary(ts)
                rows.append(dict(symbol=s,start=year,key=key,train=score(winner),variable=variable,
                                 exposure=exp,metrics=metrics(ts),costs=costs,trades=ts))
                print(s,year,key[3:5],variable,len(ts),round(costs['combined']['total_r'],2),flush=True)
                write_json(ROOT/'selection.json',rows)


def h4_review():
    rows = []
    for name,period,source in [('early',EARLY,STAGE.resolve()),('broker',MODERN,BROKER),
                               ('duk',MODERN,''),('hist',MODERN,checked_histdata('EURUSD'))]:
        sample = Sample('EURUSD',*period,source)
        bars = bars_for(sample,'H4','H1',source)
        for variable in (False,True):
            ts,exp = replay(sample,bars,FIXED,'H4','H1',variable)
            costs = cost_summary(ts)
            rows.append(dict(source=name,variable=variable,metrics=metrics(ts),costs=costs,
                             exposure=exp,trades=ts))
            print(name,variable,len(ts),[round(costs[k]['total_r'],2) for k in
                                         ('spread','slip','combined','severe')],flush=True)
            write_json(ROOT/'h4.json',rows)
    for start,end in [(2017,2021),(2021,2023),(2023,2025),(2025,2027)]:
        sample = Sample('EURUSD',datetime(start,1,1),min(MODERN[1],datetime(end,1,1)),BROKER)
        bars = bars_for(sample,'H4','H1',BROKER)
        for variable in (False,True):
            ts,exp = replay(sample,bars,FIXED,'H4','H1',variable)
            rows.append(dict(source=str(start),variable=variable,metrics=metrics(ts),costs=cost_summary(ts),
                             exposure=exp,trades=ts))
            write_json(ROOT/'h4.json',rows)


def later_check():
    """Reserve remaining post-July coverage for the unchanged H4 candidate."""
    results = []
    for name,source,end in [('IC Markets',BROKER,datetime(2026,9,17)),
                            ('Dukascopy','',datetime(2026,11,19))]:
        sample = Sample('EURUSD',MODERN[1],end,source)
        bars = bars_for(sample,'H4','H1',source)
        for variable in (False,True):
            ts,exposure = replay(sample,bars,FIXED,'H4','H1',variable)
            results.append(dict(source=name,end_exclusive=end,variable=variable,exposure=exposure,
                                costs=cost_summary(ts),trades=ts))
    write_json(ROOT/'later.json',results)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    stage()
    frozen()
    sweep()
    scenarios()
    selection()
    cross_checks()
    h4_review()
    later_check()
