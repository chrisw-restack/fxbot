"""Compare matching multi-year EmaFib replays after audit_emafib_archives.py."""
from datetime import datetime
import json
import logging
from pathlib import Path

import pandas as pd

from data.histdata_provenance import metadata_path, validate_frame, validate_output_metadata, write_json
from fetch_data_histdata import read_histdata_zip, save_timeframe
from research_emafib_extended import (
    ROOT, STAGE, PAIRS, FIB, FIXED, Sample, bars_for, cost_summary, replay,
)


def prepare(symbol):
    frames, receipts = [], []
    for year in range(2012, 2017):
        folder = (ROOT/'archive_checks'/f'{symbol}_{year}'/'raw' if year < 2016
                  else Path('data/raw/histdata'))
        part = read_histdata_zip(folder/f'DAT_ASCII_{symbol}_M1_{year}.zip')
        assert part.time.min() < datetime(year,1,8) and part.time.max() > datetime(year,12,24)
        receipts.append(part.attrs.pop('histdata_source'))
        frames.append(part)
    minutes = pd.concat(frames,ignore_index=True)
    validate_frame(minutes,symbol)
    dest = ROOT/'histdata_2012_2016'/symbol
    for tf in ('M5','H1','H4','D1'):
        save_timeframe(minutes,symbol,tf,dest,receipts)
        path, = dest.glob(f'{symbol}_{tf}_*.csv')
        validate_output_metadata(path,json.loads(metadata_path(path).read_text()))
    return dest.resolve()


def run():
    result = []
    for symbol in PAIRS:
        hist = prepare(symbol)
        for source, path in [('HistData',hist),('Dukascopy',STAGE.resolve())]:
            sample = Sample(symbol,datetime(2012,7,5),datetime(2017,1,1),path)
            for bias, key in [('H4',FIXED),('D1',FIXED),('D1',FIB)]:
                bars = bars_for(sample,bias,'H1',path)
                for variable in (False,True):
                    trades, exposure = replay(sample,bars,key,bias,'H1',variable)
                    costs = cost_summary(trades)
                    result.append(dict(symbol=symbol,source=source,bias=bias,key=key,variable=variable,
                                       costs=costs,exposure=exposure,trades=trades))
                    print(symbol,source,bias,key[3],variable,len(trades),round(costs['spread']['total_r'],2),
                          round(costs['combined']['total_r'],2),exposure,flush=True)
                    write_json(ROOT/'matched_archives.json',result)


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    run()
