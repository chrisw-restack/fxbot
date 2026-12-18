"""Read-only EURUSD quote sample for a running IC Markets MT5 DEMO terminal."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

UTC = timezone.utc
FIELDS = ('digits','point','trade_tick_size','trade_tick_value','trade_contract_size',
          'volume_min','volume_max','volume_step','trade_stops_level','trade_freeze_level',
          'trade_exemode','filling_mode','order_mode','spread_float','swap_mode','swap_long',
          'swap_short','swap_rollover3days','currency_profit','currency_margin')


def windows():
    # Query UTC-aware bounds. Preserve the terminal's raw clock for later verification.
    for year in range(2026,2016,-1):
        for month in (7,1):
            day = datetime(year,month,7,12,tzinfo=UTC)
            day += timedelta(days=(2-day.weekday())%7)
            yield day,day+timedelta(minutes=30)
    for date in ('2022-09-11','2024-11-24','2025-02-02','2026-04-19'):
        start = datetime.fromisoformat(date).replace(tzinfo=UTC,hour=19)
        yield start,start+timedelta(hours=8)


def running_terminal(selected):
    command = "Get-Process -Name terminal64 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Path"
    output = subprocess.run(['powershell.exe','-NoProfile','-Command',command],
                            capture_output=True,text=True,check=False).stdout
    paths = [Path(s.strip()) for s in output.splitlines() if s.strip()]
    if selected:
        paths = [p for p in paths if p==Path(selected)]
    if len(paths)!=1:
        raise SystemExit('Expected one running MT5 terminal. If multiple are open, use --terminal "C:\\path\\terminal64.exe".')
    return paths[0]


def collect(mt5,symbol,folder):
    acct = mt5.account_info()
    terminal = mt5.terminal_info()
    if not terminal or not terminal.connected or not acct or acct.trade_mode!=mt5.ACCOUNT_TRADE_MODE_DEMO:
        raise SystemExit('Connect to your IC Markets DEMO account in MT5 first.')
    if 'icmarkets' not in (acct.company+acct.server).lower().replace(' ',''):
        raise SystemExit('The active terminal does not identify as IC Markets.')
    if not symbol.upper().startswith('EURUSD') or not symbol.replace('.','').replace('_','').replace('-','').isalnum():
        raise SystemExit('Only EURUSD or a broker-suffixed EURUSD symbol is supported.')
    info = mt5.symbol_info(symbol)
    if not info or not info.visible:
        raise SystemExit('Show EURUSD in Market Watch. For a suffix use --symbol followed by the exact symbol.')
    now = datetime.now(UTC)
    report = dict(collected_utc=now.isoformat(),symbol=symbol,server=acct.server,
                  account_currency=acct.currency,terminal_build=terminal.build,
                  specification={k:getattr(info,k,None) for k in FIELDS},
                  clock='Unadjusted MT5 timestamps, UTC-aware request bounds',windows=[])
    dest = folder/f"EURUSD_probe_{now:%Y%m%d_%H%M%S}.zip"
    with ZipFile(dest,'x',compression=ZIP_DEFLATED) as z:
        for start,end in windows():
            current = mt5.account_info()
            if not current or (current.login,current.server)!=(acct.login,acct.server):
                raise SystemExit('Terminal account changed. Discard the partial ZIP and retry.')
            rec = dict(start=start.isoformat(),end=end.isoformat())
            data = mt5.copy_ticks_range(symbol,start,end,mt5.COPY_TICKS_INFO)
            rec['tick_count'] = 0 if data is None else len(data)
            if not rec['tick_count']:
                rec['tick_status'] = list(mt5.last_error())
            else:
                stream = io.StringIO()
                writer = csv.writer(stream)
                writer.writerow(['time','time_msc','bid','ask','flags'])
                for t in data:
                    writer.writerow([int(t['time']),int(t['time_msc']),float(t['bid']),float(t['ask']),int(t['flags'])])
                z.writestr(f'{start:%Y%m%d}_ticks.csv',stream.getvalue())
            bars = mt5.copy_rates_range(symbol,mt5.TIMEFRAME_M5,start,end)
            rec['m5_count'] = 0 if bars is None else len(bars)
            if rec['m5_count']:
                stream = io.StringIO()
                writer = csv.writer(stream)
                writer.writerow(['time','open','high','low','close','tick_volume','spread'])
                for b in bars:
                    writer.writerow([b[k] for k in ('time','open','high','low','close','tick_volume','spread')])
                z.writestr(f'{start:%Y%m%d}_m5.csv',stream.getvalue())
            else:
                rec['m5_status'] = list(mt5.last_error())
            report['windows'].append(rec)
            print(start.date(),rec['tick_count'],'ticks,',rec['m5_count'],'M5 bars',flush=True)
        z.writestr('report.json',json.dumps(report,indent=2))
    with ZipFile(dest) as z:
        if z.testzip() is not None:
            raise RuntimeError('ZIP verification failed. Run again.')
    print('Completed. Return this file:',dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbol',default='EURUSD')
    parser.add_argument('--terminal')
    args = parser.parse_args()
    import MetaTrader5 as mt5
    path = running_terminal(args.terminal)
    if not mt5.initialize(str(path),timeout=60000):
        raise SystemExit(f'MT5 connection failed: {mt5.last_error()}')
    try:
        collect(mt5,args.symbol,Path(__file__).resolve().parent)
    finally:
        mt5.shutdown()


if __name__=='__main__':
    main()
