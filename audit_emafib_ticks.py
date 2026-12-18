"""Build UTC clock references from archived Dukascopy ticks, never trading inputs."""
import json
import shutil
import time
import zipfile
from compression import zstd
from pathlib import Path

import numpy as np
import pandas as pd
from audit_histdata_provenance import verify_clocks
from research_emafib_extended import ROOT, STAGE, PAIRS

RAW = Path('data/raw/histdata')
from data.histdata_provenance import file_hash, metadata_path, write_json, verified_archive_metadata
from fetch_data_histdata import has_verified_download
from fetch_emafib_ticks import DEST


def reduce_ticks(stream):
    frames = []
    inverted = count = 0
    for df in pd.read_csv(stream,usecols=['UTC','AskPrice','BidPrice'],chunksize=400000):
        if not df.UTC.str.endswith('+00:00').all():
            raise ValueError('Non-UTC timestamp')
        # Some archive headers invert ask and bid. Use the lower quote for timing only.
        inverted += int((df.AskPrice<df.BidPrice).sum())
        count += len(df)
        stamps = pd.to_datetime(df.UTC.str.slice(0,16),format='%Y-%m-%dT%H:%M').dt.floor('5min')
        prices = np.minimum(df.AskPrice,df.BidPrice)
        chunk = pd.DataFrame(dict(time=stamps,close=prices))
        if not stamps.is_monotonic_increasing or not (prices>0).all():
            raise ValueError('Invalid tick sequence')
        frames.append(chunk.drop_duplicates('time',keep='last'))
    result = pd.concat(frames,ignore_index=True)
    if not result.time.is_monotonic_increasing:
        raise ValueError('Out-of-order chunks')
    return result.drop_duplicates('time',keep='last'),dict(ticks=count,inverted=inverted)


def reference(symbol,year,folder):
    src = DEST/f'{symbol}_tick_UTC+0_00_{year}-Parse.csv.zst.zip'
    receipt = json.loads(src.with_suffix('.json').read_text())
    assert receipt['tls_verified'] and file_hash(src)==receipt['sha256']
    path = folder/f'{symbol}_M5_{year}.csv'
    if path.exists() and metadata_path(path).exists():
        prior = json.loads(metadata_path(path).read_text())
        if prior['sha256']==file_hash(path) and prior['source']==receipt:
            return
    with zipfile.ZipFile(src) as z, z.open(src.stem) as compressed, zstd.open(compressed,'rb') as stream:
        frame,stats = reduce_ticks(stream)
    assert frame.time.dt.year.eq(year).all()
    if year==2011:
        other, = STAGE.glob(f'{symbol}_M5_*.csv')
        joint = frame.merge(pd.read_csv(other,parse_dates=['time']),on='time')
        returns = joint[['close_x','close_y']].pct_change()[joint.time.diff()==pd.Timedelta(minutes=5)]
        stats.update(overlap=len(returns),rho=returns.rank().corr().iloc[0,1],overlap_hash=file_hash(other))
        assert len(returns)>5000 and stats['rho']>.9,stats
    frame.to_csv(path,index=False)
    write_json(metadata_path(path),dict(source=receipt,sha256=file_hash(path),rows=len(frame),
               method='last lower quote per UTC 5-minute interval, clock comparison only',**stats))


def check(symbol,year):
    folder = ROOT/'archive_checks'/f'{symbol}_{year}'
    raw = folder/'raw'
    raw.mkdir(parents=True,exist_ok=True)
    reference(symbol,year,folder)
    path = RAW/f'DAT_ASCII_{symbol}_M1_{year}.zip'
    assert has_verified_download(path)
    dest = raw/path.name
    shutil.copyfile(path,dest)
    shutil.copyfile(metadata_path(path),metadata_path(dest))
    verify_clocks(raw,quarantine_conflicts=True,reference_dir=folder,audit_output=folder)
    proof = verified_archive_metadata(dest)['clock_verification']
    return dict(clock=proof['source_clock'],windows=len(proof['windows']),
                min_corr=min(w['scores'][str(w['observed_shift'])]['correlation'] for w in proof['windows']))


def record(status):
    for name, result in status.items():
        report = ROOT/'archive_checks'/name/'clock_audit.json'
        if 'error' in result and report.exists():
            failures = json.loads(report.read_text())['failures']
            if failures:
                result['detail'] = failures[0]['error']
    write_json(DEST.parent/'clocks.json',status)
    path = ROOT/'archive_status.json'
    inventory = json.loads(path.read_text()) if path.exists() else {}
    for name, result in status.items():
        inventory[name] = 'verified' if 'clock' in result else result.get('detail',result.get('error'))
    write_json(path,inventory)


def run(wait=False):
    status = {}
    pending = [(s,y) for y in range(2011,2003,-1) for s in PAIRS]
    while pending:
        for s,y in pending.copy():
            if not (DEST/f'{s}_tick_UTC+0_00_{y}-Parse.csv.zst.json').exists():
                continue
            try:
                result = check(s,y)
            except Exception as exc:
                result = dict(error=repr(exc))
            print(s,y,result,flush=True)
            status[f'{s}_{y}'] = result
            record(status)
            pending.remove((s,y))
        if not wait or not pending or (DEST/'finished').exists():
            break
        time.sleep(10)


if __name__=='__main__':
    import sys
    run('--wait' in sys.argv)
