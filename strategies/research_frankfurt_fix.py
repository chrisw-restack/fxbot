"""FX bracket adaptation of the Frankfurt benchmark's documented clock change."""

from collections import deque
from datetime import date, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from dateutil.easter import easter

from models import BarEvent, Signal
from strategies.research_session_signals import _Atr, _utc

FRANKFURT = ZoneInfo('Europe/Berlin')
BENCHMARK_CHANGE = date(2016, 7, 1)


@lru_cache(maxsize=24)
def target_holidays(year):
    sunday = easter(year)
    return frozenset((date(year, 1, 1), sunday - timedelta(days=2), sunday + timedelta(days=1),
                      date(year, 5, 1), date(year, 12, 25), date(year, 12, 26)))


def benchmark_time(day):
    return time(14, 15) if day < BENCHMARK_CHANGE else time(14)


class FrankfurtFixStrategy:
    NAME = 'ResearchFrankfurtFix'
    ORDER_TYPE = 'MARKET'
    TIMEFRAMES = ('M15', 'M5')

    def __init__(self, tf_entry='M15', tf_fill='M5', threshold_bps=2):
        if (tf_entry, tf_fill) != self.TIMEFRAMES:
            raise ValueError('Frankfurt benchmark uses M15 signals and M5 fills')
        self.threshold = threshold_bps / 10_000
        self.reset()

    def reset(self):
        self._windows: dict[str, deque] = {}
        self._atr: dict[str, _Atr] = {}

    def warmup_requirements(self):
        return {'M15': 15}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != 'M15':
            return None
        window = self._windows.setdefault(event.symbol, deque(maxlen=15))
        window.append(event)
        atr = self._atr.get(event.symbol)
        if atr is None:
            self._atr[event.symbol] = atr = _Atr()
        atr.update(event)
        close = _utc(event.timestamp + timedelta(minutes=15)).astimezone(FRANKFURT)
        day = close.date()
        if (close.weekday() >= 5 or close.time() != benchmark_time(day) or day in target_holidays(day.year)
                or len(window) != 15 or event.timestamp - window[0].timestamp != timedelta(minutes=210)):
            return None
        change = event.close / window[-8].open - 1
        usd_base = event.symbol.startswith('USD')
        usd_strength = change if usd_base else -change
        if usd_strength <= self.threshold:
            return None
        direction = 'SELL' if usd_base else 'BUY'
        stop = atr.stop(event.close, direction, 1.5)
        return Signal(event.symbol, direction, self.ORDER_TYPE, event.close, stop, self.NAME,
                      event.timestamp, entry_timeframe='M15')
