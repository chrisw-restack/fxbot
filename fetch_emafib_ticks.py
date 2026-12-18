"""Download individual UTC tick exports for clock checks only (Python 3.14+)."""
from compression import zstd
from pathlib import Path
import time
from urllib.parse import quote, urlsplit
import zipfile
import requests
from data.histdata_provenance import file_hash, write_json

DEST = Path('output/emafib_h4_20261217/ticks')
BASE = 'https://www.kaggle.com/api/v1/datasets/download/mathurinache/dukascopy-forex-tick-data-20082019/'


def download(symbol, year):
    name = f'{symbol}_tick_UTC+0_00_{year}-Parse.csv.zst'
    url = BASE + quote(f'Dukascopy_Forex_Tick_Data_2008-2019/data/majors/{symbol}/{name}',safe='')
    target = DEST / (name+'.zip')
    receipt = target.with_suffix('.json')
    if receipt.exists() and target.exists():
        import json
        if json.loads(receipt.read_text())['sha256']==file_hash(target):
            return
    partial = target.with_suffix('.part')
    with requests.get(url,stream=True,timeout=(15,75)) as r:
        r.raise_for_status()
        assert all(urlsplit(x.url).scheme=='https' for x in [*r.history,r])
        with partial.open('wb') as f:
            for chunk in r.iter_content(524288):
                f.write(chunk)
    with zipfile.ZipFile(partial) as z:
        assert z.namelist()==[name] and z.testzip() is None
    partial.replace(target)
    write_json(receipt,dict(url=url,sha256=file_hash(target),tls_verified=True))
    print(symbol,year,target.stat().st_size,flush=True)


if __name__=='__main__':
    DEST.mkdir(exist_ok=True,parents=True)
    for year in range(2011,2003,-1):
        for symbol in ['EURUSD','USDJPY']:
            for attempt in range(3):
                try:
                    download(symbol,year)
                    break
                except Exception as e:
                    print(symbol,year,type(e).__name__,str(e)[:80],flush=True)
                    time.sleep(3)
