"""Independent of HistData clocks. Check archived tick quotes against native bid bars."""
import json
import logging
import zipfile
from compression import zstd
from datetime import datetime
import numpy as np
import pandas as pd
from audit_emafib_ticks import DEST, STAGE, file_hash, write_json, metadata_path, PAIRS
from data.histdata_provenance import validate_frame
from fetch_data_histdata import resample
from research_emafib_h4 import OUT, H4Sample, check, LEADER, FIXED

AGG = dict(open='first',high='max',low='min',close='last',volume='sum')


def build(symbol,year):
    src = DEST/f'{symbol}_tick_UTC+0_00_{year}-Parse.csv.zst.zip'
    receipt = json.loads(src.with_suffix('.json').read_text())
    assert receipt['tls_verified'] and file_hash(src)==receipt['sha256']
    path = OUT/'bid'/f'{symbol}_{year}.csv'
    path.parent.mkdir(exist_ok=True)
    if metadata_path(path).exists():
        prior = json.loads(metadata_path(path).read_text())
        if prior['source']==receipt and prior['sha256']==file_hash(path):
            return pd.read_csv(path,parse_dates=['time'])
    frames = []
    with zipfile.ZipFile(src) as z, z.open(src.stem) as compressed, zstd.open(compressed,'rb') as stream:
        for df in pd.read_csv(stream,usecols=['UTC','AskPrice','BidPrice'],chunksize=400000):
            assert df.UTC.str.endswith('+00:00').all()
            assert (df.AskPrice<=df.BidPrice).all(), 'ambiguous quote orientation'
            # The column labelled AskPrice is the bid in these files.
            stamps = pd.to_datetime(df.UTC.str.slice(0,16),format='%Y-%m-%dT%H:%M').dt.floor('5min')
            assert stamps.is_monotonic_increasing and (df.AskPrice>0).all()
            frames.append(df.AskPrice.groupby(stamps.rename('time')).agg(['first','max','min','last','size'])
                          .set_axis(list(AGG),axis=1))
    chunks = pd.concat(frames)
    assert chunks.index.is_monotonic_increasing
    bars = chunks.groupby(level=0).agg(AGG).reset_index()
    validate_frame(bars,symbol)
    assert bars.time.dt.year.eq(year).all() and bars.time.dt.month.nunique()==12
    stats = dict(rows=len(bars),max_gap=str(bars.time.diff().max()),ticks=int(bars.volume.sum()))
    if year==2011:
        other, = STAGE.glob(f'{symbol}_M5_*.csv')
        joint = bars.merge(pd.read_csv(other,parse_dates=['time']),on='time')
        same = np.logical_and.reduce([abs(joint[k+'_x']-joint[k+'_y'])<1e-7 for k in ['open','high','low','close']])
        stats.update(overlap=len(joint),same=int(same.sum()),overlap_hash=file_hash(other))
        print(symbol,stats,flush=True)
        write_json(OUT/'bid'/f'{symbol}_overlap.json',stats)
        if len(joint)<=15000 or same.mean()<=.99:
            return None
    bars.to_csv(path,index=False)
    write_json(metadata_path(path),dict(source=receipt,sha256=file_hash(path),**stats))
    print(symbol,year,stats,flush=True)
    return bars


def run():
    rows = []
    for symbol in PAIRS:
        blocks = []
        for year in range(2011,2003,-1):
            if not (DEST/f'{symbol}_tick_UTC+0_00_{year}-Parse.csv.zst.json').exists():
                break
            block = build(symbol,year)
            if block is None:
                print(symbol,'excluded from tick replay by OHLC overlap check',flush=True)
                break
            blocks.append(block)
        if len(blocks)<8:
            continue
        bars = pd.concat(blocks[::-1],ignore_index=True)
        validate_frame(bars,symbol)
        folder = (OUT/'tick_bars'/symbol).resolve()
        folder.mkdir(parents=True,exist_ok=True)
        for tf in ['M5','H1','H4','D1']:
            frame = bars if tf=='M5' else resample(bars,tf)
            path = folder/f'{symbol}_{tf}_{frame.time.min():%Y%m%d}-{frame.time.max():%Y%m%d}.csv'
            frame.to_csv(path,index=False)
        sample = H4Sample((datetime(2004,7,5),datetime(2012,1,1)),folder,symbol)
        row = dict(symbol=symbol)
        for label,key in [('leader',LEADER),('fixed',FIXED)]:
            result = check(sample,key)
            print(symbol,label,result['standard'],result['variable']['combined']['total_r'],flush=True)
            row[label] = result
        rows.append(row)
        write_json(OUT/'ticks_replay.json',rows)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
