"""Completed-bar confirmation of Chesler's inside-bar false break."""

from collections import deque
from dataclasses import dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from models import BarEvent, Signal


@dataclass
class Setup:
    direction: str
    confirmation: float
    stop: float
    remaining: int


class HikkakeStrategy:
    NAME = 'ResearchHikkake'
    ORDER_TYPE = 'MARKET'
    TIMEFRAMES = ('H4', 'H1')
    _MINUTES = {'M5': 5, 'M15': 15, 'H1': 60, 'H4': 240, 'D1': 1440}
    _NY = ZoneInfo('America/New_York')

    def __init__(self, tf_entry='H4', tf_fill='H1', confirmation_bars=3):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = tuple(dict.fromkeys((tf_entry, tf_fill)))
        self.confirmation_bars = confirmation_bars
        self.duration = timedelta(minutes=self._MINUTES[tf_entry])
        self.reset()

    def reset(self):
        self._prior: dict[str, deque] = {}
        self._setups: dict[str, Setup] = {}

    def warmup_requirements(self):
        # This spans a full pattern and any remaining confirmation opportunities.
        return {self.tf_entry: 3 + self.confirmation_bars}

    def _entry_session(self, bar):
        if self.tf_entry == 'D1':
            return bar.timestamp.weekday() < 5
        close = bar.timestamp + self.duration
        if bar.symbol == 'USA100':
            local = close.replace(tzinfo=ZoneInfo('UTC')).astimezone(self._NY)
            return local.weekday() < 5 and 10 <= local.hour < 16
        return close.weekday() < 5 and 8 <= close.hour < 16

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        symbol = event.symbol
        prior = self._prior.setdefault(symbol, deque(maxlen=2))
        signal = None
        setup = self._setups.get(symbol)
        if setup is not None:
            if setup.direction == 'BUY':
                setup.stop = min(setup.stop, event.low)
                confirmed = event.close > setup.confirmation
            else:
                setup.stop = max(setup.stop, event.high)
                confirmed = event.close < setup.confirmation
            setup.remaining -= 1
            if confirmed or setup.remaining == 0:
                del self._setups[symbol]
            if confirmed and self._entry_session(event):
                signal = Signal(symbol, setup.direction, self.ORDER_TYPE, event.close,
                                setup.stop, self.NAME, event.timestamp, entry_timeframe=self.tf_entry)

        if len(prior) == 2:
            mother, inside = prior
            if mother.low < inside.low and inside.high < mother.high:
                if event.low < inside.low and event.high < inside.high:
                    self._setups[symbol] = Setup('BUY', inside.high, event.low, self.confirmation_bars)
                elif event.low > inside.low and event.high > inside.high:
                    self._setups[symbol] = Setup('SELL', inside.low, event.high, self.confirmation_bars)
        prior.append(event)
        return signal
