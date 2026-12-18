"""EURUSD frozen 6R retrospective walk-forward, no model selection or terminal access."""
from datetime import datetime
import logging
from statistics import mean
from backtest_engine import BacktestEngine
from research_emafib_management import manage, account
from research_emafib_portfolio import Candidate, MODERN, BROKER, OUT, metrics, write_json
from research_emafib_h4 import H4Sample, replay, ROOT
from research_emafib_filters import KEY

DEST = OUT/'fixed_audit'
RATE = .0025
FEEDS = {'broker':BROKER,'duk':'','hist':(ROOT/'histdata_modern'/'EURUSD').resolve()}


def engine(stress):
    e = BacktestEngine(rr_ratio=2.5,risk_pct_overrides={Candidate.NAME:RATE},
                       max_open_trades=8,max_daily_loss_pct=.02)
    manage(e.execution,'fixed',stress)
    return e


def run_sample(sample,stress,e=None,strategy=None):
    e = e or engine(stress)
    ts,exposure = replay(sample,sample.bars,KEY,'H4','H1',stress,strategy or Candidate(),e)
    assert exposure==len(e.execution._positions)+len(e.execution._pending)
    return dict(**metrics(ts),**account(ts),open_positions=len(e.execution._positions),
                pending=len(e.execution._pending)),ts


def retention(fit,test):
    return test/fit if fit is not None and fit>0 and test is not None else None


def walk(name,source):
    results = {}
    totals = {'standard':[],'stress':[]}
    for year in (2021,2023,2025):
        split = datetime(year,1,1)
        fold = {}
        for part,period in [('train',(datetime(year-4,1,1),split)),
                            ('test',(split,min(datetime(year+2,1,1),MODERN[1])))]:
            sample = H4Sample(period,source)
            for cost in totals:
                row,ts = run_sample(sample,cost=='stress')
                fold.setdefault(cost,{})[part] = dict(start=period[0],end_exclusive=period[1],**row)
                write_json(DEST/name/f'{year}_{part}_{cost}.json',ts)
                if part=='test':
                    totals[cost].extend(ts)
                    ratio = retention(fold[cost]['train']['expectancy'],row['expectancy'])
                    fold[cost]['retention'] = ratio
                    print(name,year,cost,round(row['total_r'],2),ratio,flush=True)
            del sample
        results[year] = fold
        write_json(DEST/name/'folds.json',results)
    summary = {}
    for cost,ts in totals.items():
        ratios = [f[cost]['retention'] for f in results.values() if f[cost]['retention'] is not None]
        summary[cost] = dict(**metrics(ts),retention=mean(ratios) if ratios else None,
                             usable_folds=len(ratios))
    write_json(DEST/name/'summary.json',summary)
    print(name,summary,flush=True)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    for name,source in FEEDS.items():
        walk(name,source)
