"""Read-only IC Markets DEMO quote collection. Keep beside collect_eurusd_probe.py."""
import argparse
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import time
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
from collect_eurusd_probe import running_terminal, windows

UTC = timezone.utc


def requests():
    # Raw server calendar days. Stop before the protected period even on a UTC feed.
    day = datetime(2026, 7, 14, tzinfo=UTC)
    while day.year == 2026:
        if day.weekday() < 5:
            yield day, day + timedelta(days=1)
        day -= timedelta(days=1)
    for start, end in windows():
        if start.year < 2026:
            yield start, end


def collect(mt5, folder, symbol):
    account = mt5.account_info()
    info = mt5.symbol_info(symbol)
    if not info or not info.visible or not symbol.upper().startswith('EURUSD'):
        raise SystemExit('Show EURUSD in Market Watch and check --symbol.')

    def check():
        current = mt5.account_info()
        terminal = mt5.terminal_info()
        if (not account or not current or not terminal or not terminal.connected
                or current.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO
                or 'icmarkets' not in (current.company + current.server).lower().replace(' ', '')
                or (current.login, current.server) != (account.login, account.server)):
            raise SystemExit('Check the connected IC Markets DEMO account and retry.')

    check()
    dest = folder / f'EURUSD_quotes_{datetime.now(UTC):%Y%m%d_%H%M%S}.zip'
    records = []
    with ZipFile(dest, 'x', ZIP_DEFLATED, compresslevel=3) as archive:
        for start, end in requests():
            record = dict(start=start.isoformat(), end_exclusive=end.isoformat(), count=0)
            for attempt in range(2):
                check()
                ticks = mt5.copy_ticks_range(symbol, start, end, mt5.COPY_TICKS_INFO)
                status = list(mt5.last_error())
                check()
                if ticks is not None and len(ticks):
                    ms = ticks['time_msc']
                    ticks = ticks[(ms >= int(start.timestamp())*1000) & (ms < int(end.timestamp())*1000)]
                    if len(ticks):
                        break
                if not attempt:
                    time.sleep(1)
            if ticks is None or not len(ticks):
                record['empty_status'] = status
            else:
                quotes = np.empty(len(ticks), dtype=[('time_msc','<i8'), ('bid','<f8'),
                                                     ('ask','<f8'), ('flags','<u4')])
                for field in quotes.dtype.names:
                    quotes[field] = ticks[field]
                buf = io.BytesIO()
                np.save(buf, quotes, allow_pickle=False)
                name = f'{start:%Y%m%d}.npy'
                archive.writestr(name, buf.getvalue())
                record.update(count=len(quotes), file=name)
            records.append(record)
            print(start.date(), record['count'], 'ticks', flush=True)
        archive.writestr('report.json', json.dumps(dict(symbol=symbol, server=account.server,
                         clock='raw MT5 milliseconds', windows=records), indent=2))
    with ZipFile(dest) as archive:
        if archive.testzip():
            raise RuntimeError('ZIP verification failed.')
    print('Return this file:', dest)


if __name__ == '__main__':
    import MetaTrader5 as mt5
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terminal')
    parser.add_argument('--symbol', default='EURUSD')
    args = parser.parse_args()
    if not mt5.initialize(str(running_terminal(args.terminal)), timeout=60000):
        raise SystemExit(mt5.last_error())
    try:
        collect(mt5, Path(__file__).resolve().parent, args.symbol)
    finally:
        mt5.shutdown()
