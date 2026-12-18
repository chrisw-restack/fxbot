"""Common checks for read-only MT5 history collection."""
import os
from pathlib import Path

import pandas as pd

MINUTES = {'M5': 5, 'M15': 15, 'H1': 60, 'H4': 240, 'D1': 1440}


def verify_demo_terminal(mt5, path, login, server):
    terminal, account = mt5.terminal_info(), mt5.account_info()
    if terminal is None or account is None or not terminal.connected:
        raise RuntimeError('Terminal/account unavailable or disconnected')
    actual = os.path.normcase(str(Path(terminal.path).resolve()))
    expected = os.path.normcase(str(Path(path).resolve().parent))
    if actual != expected:
        raise RuntimeError('Connected terminal differs from the requested installation')
    if account.login != login or account.server != server:
        raise RuntimeError('Account identity changed during collection')
    if account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        raise RuntimeError('This collector requires a DEMO account')
    return terminal, account

def select_completed_bars(rates, timeframe, start, end, *, utc=False):
    """Select complete bars while preserving the provider's timestamp contract."""
    frame = pd.DataFrame(rates)
    if frame.empty:
        return frame
    frame['time'] = pd.to_datetime(frame['time'], unit='s', utc=utc)
    close = frame['time'] + pd.Timedelta(minutes=MINUTES[timeframe])
    return frame.loc[(frame['time'] >= start) & (close <= end)].copy()
