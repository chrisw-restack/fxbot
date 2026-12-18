"""One frozen EURUSD forward check. No parameter selection or terminal access."""
from datetime import datetime
import logging
from pathlib import Path
import shutil
import pandas as pd
from research_emafib_fixed_wf import H4Sample, run_sample, BROKER, write_json, DEST
from live_config import create_live_strategy_specs, live_risk_pct_overrides
from data.historical_loader import bar_close_time
from utils.warmup import warmup_counts
from copy import copy
from research_emafib_sweep import file
from data.histdata_provenance import file_hash

from audit_emafib_execution import audit

START = datetime(2026,7,15)
END = datetime(2026,11,20,10)
OUT = DEST/'holdout'
STAGE = (OUT/'mt5_icmarkets_utc').resolve()


def prepare():
    STAGE.mkdir(parents=True,exist_ok=True)
    info = {}
    for tf in ['M5','H4','H1','D1']:
        path = Path(file('EURUSD',tf,BROKER))
        df = pd.read_csv(path,parse_dates=['time'],index_col='time')
        assert df.index.is_unique and df.index.is_monotonic_increasing
        info[tf] = dict(source=str(path),sha256=file_hash(path))
        if tf in ('M5','H4'):
            shutil.copyfile(path,STAGE/path.name)
            if tf=='M5':
                m = df.loc['2026-01-01':].copy()
                m = m.loc[m.index<END]
                assert m.index[-1]+pd.Timedelta(minutes=5)==END
            else:
                assert df.index[-1]+pd.Timedelta(hours=4)==END
            continue
        # IC Markets starts its trading day at 17:00 New York time.
        key = m.index.floor('h')
        if tf=='D1':
            key = (m.index.tz_localize('UTC').tz_convert('America/New_York').tz_localize(None)
                   -pd.Timedelta(hours=17)).normalize()+pd.Timedelta(hours=17)
            key = key.tz_localize('America/New_York').tz_convert('UTC').tz_localize(None)
        grouped = m.groupby(key).agg(dict(open='first',high='max',low='min',close='last',volume='sum'))
        grouped = grouped[grouped.index+pd.Timedelta(hours=24 if tf=='D1' else 1)<=END]
        # September export ends during the last D1 session. Rebuild that candle too.
        if tf=='D1':
            assert df.index[-1]==pd.Timestamp('2026-09-17 21:00')
            df = df.iloc[:-1]
        overlap = grouped.loc[START:df.index[-1]]
        ref = df.loc[START:df.index[-1]]
        cols = ['open','high','low','close']
        assert overlap.index.equals(ref.index)
        matched = int(((overlap[cols]-ref[cols]).abs()<1e-7).all(axis=1).sum())
        info[tf].update(matched=matched,overlap=len(ref))
        assert matched==len(ref),info
        new = pd.concat([df,grouped[grouped.index>df.index[-1]]])
        new.to_csv(STAGE/f'EURUSD_{tf}_20160103-20261120.csv')
    return info


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    info = prepare()
    sample = H4Sample((START,END),STAGE)
    for stress in (False,True):
        label = 'stress' if stress else 'standard'
        stats,ts = run_sample(sample,stress)
        info[label] = stats
        write_json(OUT/f'{label}.json',ts)
        print(label,stats,flush=True)
        for t in ts:
            print(t['open_time'],t['close_time'],t['direction'],round(t['net_r'],3))
        if ts:
            info[label+'_rounded'] = audit(sample,stress,'rounded',OUT,'forward_')
            specs = create_live_strategy_specs()
            demo, = [s for s, symbols in specs if s.NAME=='EmaFibRetracement' and symbols==['EURUSD']]
            assert live_risk_pct_overrides()[demo.NAME]==.0025
            counts = warmup_counts(specs)
            cold = copy(sample)
            keep = set()
            for tf in demo.TIMEFRAMES:
                bars = [b for b in sample.bars if b.timeframe==tf and bar_close_time(b)<=START]
                keep.update(id(b) for b in bars[-counts['EURUSD',tf]:])
            cold.bars = [b for b in sample.bars if id(b) in keep or bar_close_time(b)>START]
            info[label+'_demo'] = audit(cold,stress,'rounded',OUT,'demo_',strategy=demo)
            for kind in ('orders','trades'):
                files = [DEST/f'{kind}_{name}_rounded_{int(stress)}.json' for name in ('forward','demo')]
                assert files[0].read_bytes()==files[1].read_bytes(),files
            print(info[label+'_rounded'])
    write_json(OUT/'summary.json',info)
