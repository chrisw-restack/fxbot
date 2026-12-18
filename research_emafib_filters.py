"""EURUSD H4/H1 62.5% 6R. Single-worker, one entry condition per trial."""
from datetime import datetime
from collections import deque
import logging
import numpy as np
import pandas as pd

from research_emafib_h4 import Sample, H4Sample, Alternate, LEADER, OUT, MODERN, BROKER, metrics, replay, cost_summary, write_json
from research_emafib_neighbours import other_feeds
from research_emafib_extended import config, bar_close_time, rollover_units

KEY = (*LEADER[:3],.625,-6,*LEADER[5:])
DEST = OUT/'filters'
FAMILIES = ('session','trend','vol')
RULES = {'base':('base',0)}
for start,end in [(9,13),(13,20),(9,16),(9,17),(9,18),(9,19),(10,20),(11,20),(12,20),(10,18),(11,19)]:
    RULES[f'session_{start}_{end}'] = ('hour',(start,end))
for kind,levels in [('h1',[.11,.125,.15,.175,.20]),('h4',[.05,.10,.15,.20,.25]),
                    ('floor',[55,60,65,70,80]),('cap',[80,90,100,110,120,140])]:
    for value in levels:
        family = 'trend' if kind in ('h1','h4') else 'vol'
        RULES[f'{family}_{kind}_{value}'] = (kind,value)

PRIMARY = tuple(RULES)
REFINED = {'base':RULES['base']}
for v in (1.05,1.1,1.15,1.2,1.25,1.3,1.4,1.5):
    REFINED[f'vol_relative_{v}'] = ('relative',v)
for v in (.1025,.105,.1075,.11,.1125,.115,.1175,.12):
    REFINED[f'trend_h1_{v}'] = ('h1',v)
RULES.update(REFINED)


def accepts(name,hour,h1,h4,atr,relative=None):
    kind,v = RULES[name]
    if kind=='hour':
        return (hour>=v[0]) & (hour<v[1])
    if kind=='h1':
        return h1>=v
    if kind=='h4':
        return h4>=v
    if kind=='floor':
        return atr>=v
    if kind=='cap':
        return atr<=v
    if kind=='relative':
        return relative<=v
    return True


def indicators(st,s,hour):
    return (hour,100*abs(st._h1_ema_fast[s]-st._h1_ema_slow[s])/st._h1_ema_slow[s],
            100*abs(st._d1_ema_fast[s]-st._d1_ema_slow[s])/st._d1_ema_slow[s],
            st._d1_atr[s]/config.PIP_SIZE[s],st.relative)


class Filtered(Alternate):
    def __init__(self,name,start=None,end=None):
        super().__init__(KEY,'H4','H1')
        self.name,self.start,self.end = name,start,end
        self.rows = []
        self.atr_history = deque(maxlen=60)
        self.relative = np.nan
        if start is not None:
            self.blocked_hours = set(range(24))

    def generate_signal(self,b):
        sig = super().generate_signal(b)
        if b.timeframe=='D1':
            atr = self._d1_atr.get(b.symbol)
            if atr:
                if len(self.atr_history)==60:
                    self.relative = atr/np.mean(self.atr_history)
                self.atr_history.append(atr)
        if b.timeframe=='H1' and self.start is not None and self.start<bar_close_time(b)<=self.end:
            self.rows.append(indicators(self,b.symbol,b.timestamp.hour))
        if sig and sig.direction!='CANCEL' and not accepts(self.name,*indicators(self,b.symbol,b.timestamp.hour)):
            self.notify_proposal_rejected(sig)
            return None
        return sig


def schedule(times):
    utc = pd.DatetimeIndex(times,tz='UTC')
    ny = utc.tz_convert('America/New_York')
    minutes = ny.hour*60+ny.minute
    return np.where((minutes>=1005)&(minutes<1035),3.,
                    np.maximum(config.BACKTEST_SPREAD_PIPS['EURUSD'],np.where((utc.hour>=7)&(utc.hour<20),.4,1.)))


def stressed(trades):
    for t in trades:
        units = rollover_units(t['open_time'],t['close_time'])
        risk = abs(t['entry_price']-t['sl'])/config.PIP_SIZE[t['symbol']]
        yield dict(t,net_r=t['net_r']-(.4+.5*units)/risk)


def choose(rows,family=''):
    """Prefer lower stressed drawdown while keeping 90% of both returns."""
    base = rows['base']
    eligible = ['base']
    for name,row in rows.items():
        if name.startswith(family) and 'invalid' not in row and all(
            row[c]['total_r']>=.9*base[c]['total_r'] and
            row[c]['max_dd_r']<=base[c]['max_dd_r'] and
            row[c]['max_loss_streak']<=base[c]['max_loss_streak'] for c in ('standard','stress')):
            eligible.append(name)
    return min(eligible,key=lambda n:(rows[n]['stress']['max_dd_r'],rows[n]['stress']['max_loss_streak'],
                                      -rows[n]['stress']['total_r']))


def screen(label,period,source,verify=False,extra=(),refined=False):
    sample = H4Sample(period,source)
    st = Filtered('base',*period)
    values = Sample.features(sample,KEY,st,ordered=True)
    sample.cache[KEY[:3]] = values
    features = np.array(st.rows).T
    spreads = schedule(sample.time),schedule(values[1])
    rows,raw = {},{}
    for name in (REFINED if refined else PRIMARY):
        mask = accepts(name,*features)
        normal = sample.screen(KEY,eligible=mask)
        variable = sample.screen(KEY,eligible=mask,spread_path=spreads)
        invalid = [t for t in normal+variable if t['sl']==t['entry_price']]
        if invalid:
            rows[name] = dict(invalid=invalid)
            print('Unscorable fill at stop',label,name,invalid[0]['open_time'],flush=True)
            continue
        rows[name] = dict(standard=metrics(normal),stress=metrics(list(stressed(variable))))
        raw[name] = normal,variable
    write_json((DEST/'refine' if refined else DEST)/f'{label}.json',rows)
    print(label,[choose(rows,f) for f in ('',*FAMILIES)],rows['base']['stress'],flush=True)
    names = ['base',*[choose(rows,f) for f in FAMILIES]] if verify else []
    for name in dict.fromkeys([*names,*extra]):
        validate(sample,name,raw[name],label)
    return rows,raw


def validate(sample,name,expected,label):
    fields = ('open_time','close_time','direction','entry_price','exit_price','net_r')
    def signature(ts):
        return [tuple(t[k] for k in fields) for t in ts]
    for variable,ts in enumerate(expected):
        trades,exp = replay(sample,sample.bars,KEY,'H4','H1',bool(variable),Filtered(name))
        assert signature(trades)==signature(ts),(label,name,variable,len(trades),len(ts))
        if variable:
            assert metrics(list(stressed(ts)))==cost_summary(trades)['combined']
        write_json(DEST/'trades'/f'{label}_{name}_{variable}.json',dict(trades=trades,exposure=exp))
    print('verified',label,name,flush=True)


def run():
    broker,_ = screen('broker',MODERN,BROKER,True,('session_9_19','trend_h1_0.11'))
    fixed = {f:choose(broker,f) for f in FAMILIES}
    fixed['base'] = 'base'
    folds = []
    histories = {n:[[],[]] for n in [*fixed,'selected']}
    for year in [2021,2023,2025]:
        split = datetime(year,1,1)
        train,_ = screen(f'train_{year}',(datetime(year-4,1,1),split),BROKER)
        test,raw = screen(f'test_{year}',(split,min(datetime(year+2,1,1),MODERN[1])),BROKER)
        fold = {}
        for label,name in dict(fixed,selected=choose(train)).items():
            fit = train[name]['standard']['expectancy']
            fold[label] = dict(name=name,retention=test[name]['standard']['expectancy']/fit if fit>0 else None,
                               **test[name])
            histories[label][0].extend(raw[name][0])
            histories[label][1].extend(stressed(raw[name][1]))
        folds.append(fold)
    write_json(DEST/'rolling.json',dict(folds=folds,totals={label:dict(standard=metrics(a),stress=metrics(b))
                                                        for label,(a,b) in histories.items()}))
    for name,period,source in other_feeds():
        screen(name,period,source)


def refine():
    for label,period,source in [('broker',MODERN,BROKER),*other_feeds()]:
        screen(label,period,source,refined=True,extra=('vol_relative_1.5',) if label=='broker' else ())


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
    refine()
