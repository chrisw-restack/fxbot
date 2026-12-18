"""Sequential EURUSD H4/H1 local grid. Run after research_emafib_h4 and tick staging."""
from datetime import datetime
from itertools import product
import logging
from statistics import mean

from research_emafib_h4 import (
    BROKER, LEADER, MODERN, OLD, OUT, ROOT, STAGE, H4Sample, check,
    cost_summary, metrics, write_json,
)

DEST = OUT/'neighbours'
ENTRIES = (.58,.60,.61,.618,.625,.64,.66)
TARGETS = tuple(i/4 for i in range(18,29))


def grid():
    for n,entry,target in product((1,2,3),ENTRIES,TARGETS):
        yield (*LEADER[:2],n,entry,-target,*LEADER[5:])


def entry_check():
    """Post-selection diagnostic only, varying entry around the 58% boundary."""
    rows = {}
    for label,period,source in [
        ('broker',MODERN,BROKER),('duk',MODERN,''),
        ('hist',MODERN,(ROOT/'histdata_modern'/'EURUSD').resolve()),
        ('old_duk',OLD,STAGE.resolve()),
        ('ticks',(datetime(2004,7,5),datetime(2012,1,1)),(OUT/'tick_bars'/'EURUSD').resolve()),
    ]:
        sample = H4Sample(period,source)
        rows[label] = []
        for entry in (.50,.525,.55,.56,.57,.575,.58,.585,.59,.60,.618):
            key = (*LEADER[:3],entry,-4.75,*LEADER[5:])
            rows[label].append(dict(key=key,**metrics(sample.screen(key))))
        write_json(DEST/'entry_check.json',rows)
        print(label,[round(r['total_r'],1) for r in rows[label]],flush=True)


def rank(sample,name):
    rows = [dict(key=k,**metrics(sample.screen(k))) for k in grid()]
    rows.sort(key=lambda x:-x['total_r'])
    write_json(DEST/f'{name}.json',rows)
    print(name,rows[0],flush=True)
    return rows


def summary(row):
    return {k:v for k,v in row.items() if k not in ('trades','variable_trades')}


def replay_keys(sample,name,keys):
    results = {}
    for key in dict.fromkeys(keys):
        result = check(sample,key)
        tag = '_'.join(map(str,key[2:5]))
        write_json(DEST/'trades'/f'{name}_{tag}.json',result)
        results[key] = result
        print(name,tag,round(result['standard']['total_r'],2),
              round(result['variable']['combined']['total_r'],2),flush=True)
    return results


def walk(finalists):
    folds = []
    for year in (2021,2023,2025):
        split = datetime(year,1,1)
        train = H4Sample((datetime(year-4,1,1),split))
        ranking = rank(train,f'train_{year}')
        keys = dict(selected=ranking[0]['key'],**finalists)
        fit = {k:check(train,k,False)['standard'] for k in set(keys.values())}
        del train
        test = H4Sample((split,min(datetime(year+2,1,1),MODERN[1])))
        rows = replay_keys(test,f'test_{year}',keys.values())
        fold = {}
        for label,k in keys.items():
            ratio = rows[k]['standard']['expectancy']/fit[k]['expectancy'] if fit[k]['expectancy']>0 else None
            fold[label] = dict(**rows[k],train=fit[k],retention=ratio)
        folds.append(fold)
        write_json(DEST/'folds.json',[{k:summary(v) for k,v in f.items()} for f in folds])
    totals = {}
    for label in folds[0]:
        totals[label] = dict(standard=metrics([t for f in folds for t in f[label]['trades']]),
                             variable=cost_summary([t for f in folds for t in f[label]['variable_trades']]),
                             retention=mean(f[label]['retention'] for f in folds if f[label]['retention'] is not None))
    write_json(DEST/'rolling.json',totals)


def other_feeds():
    return [
        ('ticks',(datetime(2004,7,5),datetime(2012,1,1)),(OUT/'tick_bars'/'EURUSD').resolve()),
        ('early_hist',(datetime(2009,7,5),datetime(2012,1,1)),(OUT/'histdata'/'EURUSD_2009_2011').resolve()),
        ('old_duk',OLD,STAGE.resolve()),('old_hist',OLD,(ROOT/'histdata_2012_2016'/'EURUSD').resolve()),
        ('duk',MODERN,''),('hist',MODERN,(ROOT/'histdata_modern'/'EURUSD').resolve())]


def followup():
    """Selected after inspecting several feeds. These are descriptive results."""
    key = (*LEADER[:3],.625,-6,*LEADER[5:])
    results = {}
    periods = [('broker',MODERN,BROKER),*other_feeds()]
    for y in (2021,2023,2025):
        periods.append((f'test_{y}',(datetime(y,1,1),min(datetime(y+2,1,1),MODERN[1])),BROKER))
    for name,period,source in periods:
        sample = H4Sample(period,source)
        results[name] = summary(replay_keys(sample,name,[key])[key])
        write_json(DEST/'followup.json',results)


def run():
    sample = H4Sample(MODERN)
    rows = rank(sample,'broker')
    axis = [r for r in rows if r['key'][2:4]==LEADER[2:4]]
    finalists = dict(baseline=LEADER,target=axis[0]['key'],winner=rows[0]['key'])
    write_json(DEST/'finalists.json',finalists)
    keys = list(finalists.values()) + [r['key'] for r in axis if r['key'][4]*2%1==0]
    results = replay_keys(sample,'broker',keys)
    write_json(DEST/'targets.json',[summary(results[k]) for k in sorted(results,key=lambda k:-k[4])])
    feeds = {'broker':{label:summary(results[k]) for label,k in finalists.items()}}
    del sample
    walk(finalists)
    for name,period,source in other_feeds():
        sample = H4Sample(period,source)
        rank(sample,name)
        results = replay_keys(sample,name,finalists.values())
        feeds[name] = {label:summary(results[k]) for label,k in finalists.items()}
        write_json(DEST/'feeds.json',feeds)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
    entry_check()
    followup()
