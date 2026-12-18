"""EURUSD H4/H1 research only. Sequential selection on closed net R."""
from datetime import datetime
from itertools import product
import json
import logging
from pathlib import Path
from research_emafib_extended import (
    Alternate, Sample, FIXED, BROKER, MODERN, ROOT, STAGE, bars_for, metrics,
    replay, cost_summary, checked_histdata, metadata_path, validate_output_metadata, write_json,
)

OUT = Path('output/emafib_h4_20261217')
OLD = datetime(2012,7,5), MODERN[0]
LEADER = (10,20,2,.618,-5,10,.001,0)


def grid():
    for entry, target in product([.618,.66,.705,.75,.786], [2,3,3.5,4,5]):
        base = (*FIXED[:3],entry,-target,*FIXED[5:])
        yield base
        for fast, slow in [(8,21),(12,26)]:
            yield (fast,slow,*base[2:])
        for i, values in [(2,[2,4]),(5,[30,50]),(6,[.0005,.0015]),(7,[10,24])]:
            for value in values:
                yield (*base[:i],value,*base[i+1:])


class H4Sample(Sample):
    def __init__(self, period, source=BROKER, symbol='EURUSD'):
        if 'histdata' in str(source):
            path, = Path(source).glob(f'{symbol}_M5_*.csv')
            validate_output_metadata(path,json.loads(metadata_path(path).read_text()))
        super().__init__(symbol,*period,source)
        self.bars = bars_for(self,'H4','H1',source)

    def features(self,key):
        st = Alternate(key,'H4','H1')
        st.blocked_hours = set(range(24))
        return super().features(key,st,ordered=True)


def rank(sample,label):
    rows = [dict(key=k,**metrics(sample.screen(k))) for k in grid()]
    rows.sort(key=lambda r:-r['total_r'])
    write_json(OUT/f'{label}.json',rows)
    print(label,rows[0],flush=True)
    return rows[0]['key']


def check(sample,key,stress=True):
    actual, exposure = replay(sample,sample.bars,key,'H4','H1')
    fields = ('open_time','close_time','direction','entry_price','exit_price','net_r')
    def signature(ts):
        return [tuple(t[k] for k in fields) for t in ts]
    expected = sample.screen(key)
    assert signature(actual)==signature(expected), (key,len(actual),len(expected),sample.start)
    result = dict(key=key,standard=metrics(actual),trades=actual,exposure=exposure)
    if stress:
        ts, exp = replay(sample,sample.bars,key,'H4','H1',True)
        result.update(variable=cost_summary(ts),variable_trades=ts,variable_exposure=exp)
    return result


def frozen_comparison():
    """Descriptive only. The full-grid leader has already seen these dates."""
    rows = []
    for start,end in [(2017,2021),(2021,2023),(2023,2025),(2025,2027)]:
        sample = H4Sample((datetime(start,1,1),min(datetime(end,1,1),MODERN[1])))
        rows.append(dict(start=start,leader=check(sample,LEADER),fixed=check(sample,FIXED)))
        write_json(OUT/'blocks.json',rows)


def run():
    OUT.mkdir(parents=True,exist_ok=True)
    folds = []
    for year in [2021,2023,2025]:
        train = H4Sample((datetime(year-4,1,1),datetime(year,1,1)))
        winner = rank(train,f'train_{year}')
        test = H4Sample((train.end,min(datetime(year+2,1,1),MODERN[1])))
        fold = dict(start=test.start,end=test.end)
        for label,key in [('selected',winner),('fixed',FIXED)]:
            fit = check(train,key,False)['standard']
            result = check(test,key)
            fold[label] = dict(train=fit,retention=result['standard']['expectancy']/fit['expectancy']
                               if fit['expectancy']>0 else None,**result)
            print(year,label,result['standard'],flush=True)
        folds.append(fold)
        write_json(OUT/'folds.json',folds)
        del train,test
    summary = {}
    for label in ['selected','fixed']:
        summary[label] = dict(standard=metrics([t for f in folds for t in f[label]['trades']]),
                              variable=cost_summary([t for f in folds for t in f[label]['variable_trades']]))
    write_json(OUT/'summary.json',summary)
    feeds = {}
    for name,period,source in [('broker',MODERN,BROKER),('duk',MODERN,''),
                               ('hist',MODERN,checked_histdata('EURUSD')),
                               ('old_duk',OLD,STAGE.resolve()),
                               ('old_hist',OLD,(ROOT/'histdata_2012_2016'/'EURUSD').resolve())]:
        sample = H4Sample(period,source)
        if name=='broker':
            leader = rank(sample,'full')
            assert leader==LEADER
        feeds[name] = {label:check(sample,key) for label,key in [('leader',leader),('fixed',FIXED)]}
        print(name,[row['standard']['total_r'] for row in feeds[name].values()],flush=True)
        write_json(OUT/'feeds.json',feeds)
    frozen_comparison()


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
