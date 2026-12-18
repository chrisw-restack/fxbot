"""Replay current DEMO definitions offline. The candidate supplies its own fixed 6R TP."""
from datetime import datetime, timedelta
import logging
import numpy as np
import pandas as pd
import config
from backtest_engine import BacktestEngine
from live_config import create_live_strategy_specs,live_risk_pct_overrides
from research_emafib_filters import KEY, Alternate, OUT, BROKER, MODERN, metrics, write_json
from research_emafib_sweep import file
from data.historical_loader import load_and_merge,bar_close_time

DEST = OUT/'management'
RATES = (.001,.0025,.005)
START = datetime(2025,4,1)
END = MODERN[1]


class Candidate(Alternate):
    def __init__(self):
        super().__init__(KEY,'H4','H1')

    def generate_signal(self,b):
        sig = super().generate_signal(b)
        if sig and sig.direction!='CANCEL':
            sig.take_profit = sig.entry_price+6*(sig.entry_price-sig.stop_loss)
        return sig


def engine(rate,limited):
    overrides = live_risk_pct_overrides()
    overrides[Candidate.NAME] = rate
    e = BacktestEngine(rr_ratio=2.5,risk_pct_overrides=overrides,
                       max_open_trades=config.MAX_OPEN_TRADES,max_daily_loss_pct=config.MAX_DAILY_LOSS_PCT)
    for st,ss in create_live_strategy_specs():
        if st.NAME == Candidate.NAME:
            continue  # The comparison adds the candidate exactly once, only for nonzero risk.
        e.add_strategy(st,[s for s in ss if not limited or s not in ('CADJPY','USDCAD')])
    if rate:
        e.add_strategy(Candidate(),['EURUSD'])
    return e


def paths(limited):
    inputs = dict.fromkeys((s,tf) for st,ss in create_live_strategy_specs() for s in ss for tf in st.TIMEFRAMES
                           if not limited or s not in ('CADJPY','USDCAD'))
    inputs.update({('EURUSD',tf):None for tf in Candidate().TIMEFRAMES})
    return [file(s,tf,BROKER) for s,tf in inputs]


def stats(e):
    trades = e.execution.get_closed_trades()
    bal = np.r_[10000.,10000+np.cumsum([t['pnl'] for t in trades])]
    return dict(trades=len(trades),balance=float(bal[-1]),equity=e.execution.get_equity(),
                dd_pct=float(100*(1-bal/np.maximum.accumulate(bal)).max()),
                equity_dd_pct=e.execution.max_equity_drawdown_pct,
                open_count=len(e.execution.get_open_positions()),
                candidate=metrics([t for t in trades if t['strategy_name']==Candidate.NAME]))


def run(limited=False):
    start = MODERN[0] if limited else START
    name = 'core' if limited else 'suite'
    rates = [0,.0025] if limited else [0,*RATES]
    engines = {r:engine(r,limited) for r in rates}
    files = paths(limited)
    first = start-timedelta(days=180 if limited else 90)
    for year in range(start.year,END.year+1):
        stop = min(END,datetime(year+1,1,1))
        bars = load_and_merge(files,start=first-timedelta(days=1),end=stop)
        bars = [b for b in bars if first<bar_close_time(b)<=stop]
        for rate,e in engines.items():
            e.replay(bars,start_date=start,end_date=stop)
            print(name,year,rate,len(e.execution.get_closed_trades()),flush=True)
        first = stop
        del bars
    summary = {}
    for rate,e in engines.items():
        summary[str(rate)] = stats(e)
        write_json(DEST/f'{name}_{rate}.json',e.execution.get_closed_trades())
    write_json(DEST/f'{name}.json',dict(stats=summary,files=files,start=start,end=END))


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
    run(True)
