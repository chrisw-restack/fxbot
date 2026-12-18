"""Compare dates of realized losses and time in market in the paired suite replays."""
import json
import numpy as np
import pandas as pd
from research_emafib_portfolio import Candidate, DEST, write_json


def overlap(label):
    summary = json.loads((DEST/f'{label}.json').read_text())
    frames = {}
    for rate in summary['stats']:
        df = pd.DataFrame(json.loads((DEST/f'{label}_{rate}.json').read_text()))
        for col in ['open_time','close_time']:
            df[col] = pd.to_datetime(df[col])
        frames[rate] = df
    base = frames['0']
    both = frames['0.0025']
    ema = both[both.strategy_name==Candidate.NAME]
    def signature(frame):
        return set(frame[frame.strategy_name!=Candidate.NAME][
            ['strategy_name','symbol','direction','open_time','close_time','entry_price','exit_price']
        ].itertuples(index=False,name=None))
    results = {r:dict(removed=len(signature(base)-signature(f)),added=len(signature(f)-signature(base)))
               for r,f in frames.items()}
    output = dict(portfolio_changes=results)
    for freq in ['M','D']:
        periods = pd.period_range(summary['start'],pd.Timestamp(summary['end'])-pd.Timedelta(seconds=1),freq=freq)
        def series(df):
            return df.groupby(df.close_time.dt.to_period(freq)).pnl.sum().reindex(periods,fill_value=0)
        a,b = series(base),series(ema)
        red = (a<0)&(b<0)
        out = dict(suite_negative=int((a<0).sum()),ema_negative=int((b<0).sum()),both=int(red.sum()),
                   correlation=float(a.corr(b)),loss_dates=[str(t) for t in a.index[red]],
                   active=int((b!=0).sum()),periods=len(a))
        out['strategies'] = {}
        for name,df in base.groupby('strategy_name'):
            s = series(df)
            out['strategies'][name] = dict(negative=int((s<0).sum()),both=int(((s<0)&(b<0)).sum()),
                                         corr=float(s.corr(b)) if s.std() else None)
        output[freq] = out
    def usd(t):
        sign = 1 if t.direction=='BUY' else -1
        return sign if t.symbol.startswith('USD') else -sign if t.symbol.endswith('USD') else 0
    tags = []
    for t in ema.itertuples():
        concurrent = base[(base.open_time<t.close_time)&(base.close_time>t.open_time)]
        same = [u for u in concurrent.itertuples() if usd(t)==usd(u)]
        tags.append(dict(date=str(t.open_time),loss=t.pnl<0,concurrent=len(concurrent)>0,
                         same_usd=bool(same),same_usd_loss=t.pnl<0 and any(u.pnl<0 for u in same),
                         eurusd=bool((concurrent.symbol=='EURUSD').any())))
    output['positions'] = dict(count=len(tags),**{k:sum(t[k] for t in tags) for k in
                                  ['loss','concurrent','same_usd','same_usd_loss','eurusd']})
    write_json(DEST/f'{label}_overlap.json',output)
    print(label,results,output['positions'],flush=True)
    print({f:{k:v for k,v in output[f].items() if k not in ('loss_dates','strategies')} for f in ['M','D']})


if __name__=='__main__':
    for label in ('suite','core'):
        overlap(label)
