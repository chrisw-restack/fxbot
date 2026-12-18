"""Backward holdout for frozen H4 parameters on clock-verified pre-2012 data."""
from datetime import datetime
from itertools import groupby
import json
import logging

import pandas as pd
from data.histdata_provenance import validate_frame, verified_archive_metadata
from fetch_data_histdata import read_histdata_zip, save_timeframe
from research_emafib_h4 import (OUT, ROOT, FIXED, LEADER, check, metadata_path,
                                validate_output_metadata, write_json)


def groups(symbol):
    results = json.loads((OUT/'clocks.json').read_text())
    years = [year for year in range(2004,2012) if 'clock' in results.get(f'{symbol}_{year}',{})]
    for _,block in groupby(enumerate(years),lambda pair:pair[1]-pair[0]):
        yield [year for i,year in block]


def prepare(symbol,years):
    frames, receipts = [], []
    for year in years:
        path = ROOT/'archive_checks'/f'{symbol}_{year}'/'raw'/f'DAT_ASCII_{symbol}_M1_{year}.zip'
        verified_archive_metadata(path)
        frame = read_histdata_zip(path)
        assert frame.time.min()<datetime(year,1,9) and frame.time.max()>datetime(year,12,23)
        receipts.append(frame.attrs.pop('histdata_source'))
        frames.append(frame)
    minutes = pd.concat(frames,ignore_index=True)
    validate_frame(minutes,symbol)
    dest = OUT/'histdata'/f'{symbol}_{years[0]}_{years[-1]}'
    for tf in ['M5','H1','H4','D1']:
        save_timeframe(minutes,symbol,tf,dest,receipts)
        csv, = dest.glob(f'{symbol}_{tf}_*.csv')
        validate_output_metadata(csv,json.loads(metadata_path(csv).read_text()))
    return dest.resolve()


def run():
    from research_emafib_h4 import H4Sample
    rows = []
    for symbol in ['EURUSD','USDJPY']:
        for years in groups(symbol):
            src = prepare(symbol,years)
            start,end = datetime(years[0],7,5),datetime(years[-1]+1,1,1)
            sample = H4Sample((start,end),src,symbol)
            row = dict(symbol=symbol,start=start,end=end)
            for label,key in [('leader',LEADER),('fixed',FIXED)]:
                result = check(sample,key)
                print(symbol,years,label,result['standard'],result['variable']['combined']['total_r'],flush=True)
                row[label] = result
            rows.append(row)
            write_json(OUT/'older.json',rows)


def cross_check():
    """Keep the same two configurations for matched dates and USDJPY."""
    from research_emafib_h4 import H4Sample, MODERN, BROKER, OLD, STAGE
    rows = []
    for symbol,period,source in [
        ('EURUSD',(datetime(2009,7,5),datetime(2012,1,1)),(OUT/'tick_bars'/'EURUSD').resolve()),
        ('USDJPY',OLD,STAGE.resolve()),('USDJPY',MODERN,BROKER),
    ]:
        sample = H4Sample(period,source,symbol)
        row = dict(symbol=symbol,start=period[0],end=period[1],source=str(source))
        for label,key in [('leader',LEADER),('fixed',FIXED)]:
            result = check(sample,key)
            print(symbol,label,result['standard'],result['variable']['combined']['total_r'],flush=True)
            row[label] = result
        rows.append(row)
        write_json(OUT/'cross.json',rows)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
    cross_check()
