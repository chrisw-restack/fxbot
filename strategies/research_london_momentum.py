"""Test whether the first London hour predicts EURUSD overlap direction."""

from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from models import BarEvent, Signal


LONDON = ZoneInfo('Europe/London')
OPEN_HOUR = time(8)
DECISION_HOUR = time(13)  # Open timestamp of the bar that completes at 14:00.
STOP_BUFFER = 0.00002


def research_session(day):
    return day.weekday() < 5 and (day.month, day.day) not in ((1, 1), (12, 25))


class LondonOverlapMomentumStrategy:
    NAME = 'ResearchLondonOverlapMomentum'
    ORDER_TYPE = 'MARKET'
    TIMEFRAMES = ('H1', 'M15')

    def __init__(self, tf_entry='H1', tf_fill='M15', threshold_bps=5):
        if (tf_entry, tf_fill) != self.TIMEFRAMES:
            raise ValueError('London overlap momentum uses H1 signals and M15 fills')
        self.threshold = threshold_bps / 10_000
        self.reset()

    def reset(self):
        self._opening_returns: dict[str, tuple[datetime, float]] = {}

    def warmup_requirements(self):
        return {'H1': 6}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.symbol != 'EURUSD' or event.timeframe != 'H1':
            return None
        stamp = event.timestamp
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        local = stamp.astimezone(LONDON)
        if not research_session(local.date()):
            return None
        if local.time() == OPEN_HOUR:
            self._opening_returns[event.symbol] = (local, event.close / event.open - 1)
            return None
        if local.time() != DECISION_HOUR:
            return None
        opening = self._opening_returns.pop(event.symbol, None)
        if opening is None or opening[0].date() != local.date():
            return None
        move = opening[1]
        if abs(move) <= self.threshold:
            return None
        if move > 0:
            side, stop = 'BUY', event.low - STOP_BUFFER
        else:
            side, stop = 'SELL', event.high + STOP_BUFFER
        return Signal(event.symbol, side, self.ORDER_TYPE, event.close, stop, self.NAME,
                      event.timestamp, entry_timeframe='H1')
