"""Verify downloaded annual HistData against staged UTC M5. Never impute missing coverage."""
import json
import logging
from pathlib import Path
import shutil
from datetime import datetime
import pandas as pd

from audit_histdata_provenance import verify_clocks
from fetch_data_histdata import has_verified_download, read_histdata_zip, save_timeframe
from data.histdata_provenance import file_hash, metadata_path, validate_output_metadata, write_json
from research_emafib_extended import ROOT, STAGE, PAIRS, FIXED, FIB, Sample, replay, bars_for, metrics

RAW = Path('data/raw/histdata')


def audit_chart_files():
    """Inventory chart-service coverage without treating partial years as complete."""
    records = []
    for path in (ROOT/'duk').glob('*_M5_*.csv'):
        frame = pd.read_csv(path,parse_dates=['time'])
        records.append(dict(path=str(path),sha256=file_hash(path),rows=len(frame),
                            by_year=[dict(year=int(y),first=g.time.min(),last=g.time.max(),
                                          rows=len(g),max_gap=str(g.time.diff().max()))
                                     for y,g in frame.groupby(frame.time.dt.year)]))
    write_json(ROOT/'chart_coverage.json',records)


def check():
    audit_chart_files()
    status = {}
    for s in PAIRS:
        for year in range(2004,2016):
            path = RAW/f'DAT_ASCII_{s}_M1_{year}.zip'
            name = f'{s}_{year}'
            if not path.is_file():
                status[name] = 'not downloaded'
                continue
            if not has_verified_download(path):
                status[name] = 'unverified download'
                continue
            folder = ROOT/'archive_checks'/name
            reference = STAGE
            if year < 2012:
                from audit_emafib_ticks import reference as build_reference, DEST
                if not (DEST/f'{s}_tick_UTC+0_00_{year}-Parse.csv.zst.json').is_file():
                    status[name] = 'HTTPS receipt only, UTC reference unavailable'
                    continue
                folder.mkdir(parents=True,exist_ok=True)
                build_reference(s,year,folder)
                reference = folder
            raw = folder/'raw'
            raw.mkdir(parents=True,exist_ok=True)
            archive = raw/path.name
            shutil.copyfile(path,archive)
            shutil.copyfile(metadata_path(path),metadata_path(archive))
            try:
                verify_clocks(raw,resume=True,quarantine_conflicts=True,reference_dir=reference,audit_output=folder)
                df = read_histdata_zip(archive)
                dest = folder/'histdata'
                for tf in ('M5','H1','H4','D1'):
                    save_timeframe(df,s,tf,dest,[df.attrs['histdata_source']])
                    csv, = dest.glob(f'{s}_{tf}_*.csv')
                    validate_output_metadata(csv,json.loads(metadata_path(csv).read_text()))
                status[name] = 'verified'
                sample = Sample(s,datetime(year,7,5),datetime(year+1,1,1),dest.resolve())
                results = []
                for bias,key in [('D1',FIB),('D1',FIXED),('H4',FIXED)]:
                    bars = bars_for(sample,bias,'H1',dest.resolve())
                    ts,exp = replay(sample,bars,key,bias)
                    results.append(dict(symbol=s,year=year,bias=bias,key=key,metrics=metrics(ts),exposure=exp))
                write_json(folder/'results.json',results)
            except (ValueError,RuntimeError,AssertionError) as exc:
                status[name] = f'check failed: {exc!r}'
    write_json(ROOT/'archive_status.json',status)
    print({k:v for k,v in status.items() if v!='not downloaded'})


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    check()
