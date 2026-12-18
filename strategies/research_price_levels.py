"""Historical range compression and round-number rejection entries."""

from collections import deque
from dataclasses import dataclass
from datetime import date, time, timedelta, timezone
from math import ceil, floor
from zoneinfo import ZoneInfo

from models import BarEvent, Signal


def _round_levels(price, spacing):
    lower = round(floor(price / spacing + 1e-9) * spacing, 8)
    upper = round(ceil(price / spacing - 1e-9) * spacing, 8)
    return lower, upper


@dataclass
class _WeekdayRanges:
    date: date
    high: float
    low: float
    recent: deque
    narrow: bool = False
    signaled: bool = False


class NarrowRangeBreakoutStrategy:
    NAME = 'ResearchNarrowRangeBreakout'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='H4', tf_fill='H1', days=7):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.days = days
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: (self.days + 2) * (6 if self.tf_entry == 'H4' else 24)}

    def reset(self):
        self._ranges: dict[str, _WeekdayRanges] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry or event.timestamp.weekday() >= 5:
            return None
        day = event.timestamp.date()
        state = self._ranges.get(event.symbol)
        if state is None:
            state = _WeekdayRanges(day, event.high, event.low, deque(maxlen=self.days))
            self._ranges[event.symbol] = state
        elif day != state.date:
            state.recent.append((state.high, state.low))
            prior_range = state.high - state.low
            state.narrow = (len(state.recent) == self.days and prior_range > 0
                            and all(prior_range < high - low for high, low in list(state.recent)[:-1]))
            state.date = day
            state.high = event.high
            state.low = event.low
            state.signaled = False
        else:
            state.high = max(state.high, event.high)
            state.low = min(state.low, event.low)
        if not state.narrow or state.signaled:
            return None
        high, low = state.recent[-1]
        if event.close > high:
            direction, stop = 'BUY', low
        elif event.close < low:
            direction, stop = 'SELL', high
        else:
            return None
        state.signaled = True
        return Signal(event.symbol, direction, 'MARKET', event.close, stop, self.NAME, event.timestamp)


class RoundNumberReversalStrategy:
    NAME = 'ResearchRoundNumberReversal'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='H4', tf_fill='H1', spacing_pips=50):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.spacing_pips = spacing_pips

    def reset(self):
        pass  # Each signal depends only on its completed candle.

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        pip = 0.01 if event.symbol.endswith('JPY') else 0.0001
        spacing = self.spacing_pips * pip
        lower, upper = _round_levels(event.open, spacing)
        buffer = spacing * 0.10
        long_setup = (event.open >= lower + buffer and lower - 2 * buffer <= event.low <= lower
                      and lower + buffer <= event.close <= lower + 4 * buffer)
        short_setup = (event.open <= upper - buffer and upper <= event.high <= upper + 2 * buffer
                       and upper - 4 * buffer <= event.close <= upper - buffer)
        if long_setup == short_setup:
            return None
        direction, stop = ('BUY', event.low - buffer) if long_setup else ('SELL', event.high + buffer)
        return Signal(event.symbol, direction, 'MARKET', event.close, stop, self.NAME, event.timestamp)


class RoundNumberCascadeStrategy:
    NAME = 'ResearchRoundNumberCascade'
    ORDER_TYPE = 'MARKET'
    NY = ZoneInfo('America/New_York')

    def __init__(self, tf_entry='M15', tf_fill='M5', spacing_pips=100):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.spacing_pips = spacing_pips
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 2}

    def reset(self):
        self._previous: dict[str, BarEvent] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        utc = event.timestamp
        if utc.tzinfo is None:
            utc = utc.replace(tzinfo=timezone.utc)
        local = utc.astimezone(self.NY)
        if local.weekday() >= 5 or not time(8) <= local.time() < time(16):
            return None
        previous = self._previous.get(event.symbol)
        self._previous[event.symbol] = event
        if previous is None or event.timestamp - previous.timestamp != timedelta(minutes=15):
            return None
        pip = 0.01 if event.symbol.endswith('JPY') else 0.0001
        spacing = self.spacing_pips * pip
        lower, upper = _round_levels(previous.close, spacing)
        if upper + spacing * .05 <= event.close <= upper + spacing * .30:
            side, stop = 'BUY', upper - spacing * .10
        elif lower - spacing * .30 <= event.close <= lower - spacing * .05:
            side, stop = 'SELL', lower + spacing * .10
        else:
            return None
        return Signal(event.symbol, side, 'MARKET', event.close, stop, self.NAME, event.timestamp)


class FailedChannelBreakStrategy:
    NAME = 'ResearchFailedChannelBreak'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='D1', tf_fill='H1', lookback=20):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.lookback = lookback
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: self.lookback}

    def reset(self):
        self._window: dict[str, deque] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        if event.symbol not in self._window:
            self._window[event.symbol] = deque(maxlen=self.lookback)
        window = self._window[event.symbol]
        if len(window) < self.lookback:
            window.append(event)
            return None

        prior_low = min(bar.low for bar in window)
        prior_high = max(bar.high for bar in window)
        recent = (window[-1], window[-2], window[-3])
        long_setup = (event.low < prior_low < event.close and all(bar.low > prior_low for bar in recent))
        short_setup = (event.high > prior_high > event.close and all(bar.high < prior_high for bar in recent))
        window.append(event)
        if long_setup == short_setup:
            return None
        direction, stop = ('BUY', event.low) if long_setup else ('SELL', event.high)
        return Signal(event.symbol, direction, 'MARKET', event.close, stop, self.NAME, event.timestamp)
