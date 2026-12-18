"""Historical research entries. The engine attaches take-profit from the fill."""

from collections import deque
from dataclasses import dataclass, field
from datetime import time, timezone
from zoneinfo import ZoneInfo

from models import BarEvent, Signal
from strategies.us_cash_calendar import cash_holidays


@dataclass
class _RollingPrices:
    closes: deque
    true_ranges: deque = field(default_factory=lambda: deque(maxlen=14))
    avg_gain: float = 0.0
    avg_loss: float = 0.0
    moves: int = 0

    def update(self, bar: BarEvent):
        previous = self.closes[-1] if self.closes else bar.open
        self.true_ranges.append(max(bar.high - bar.low, abs(bar.high - previous),
                                    abs(bar.low - previous)))
        if self.closes:
            gain = max(0.0, bar.close - previous)
            loss = max(0.0, previous - bar.close)
            self.moves += 1
            # Seed Wilder RSI with the mean of the first two price changes.
            weight = 1.0 if self.moves == 1 else 0.5
            self.avg_gain += (gain - self.avg_gain) * weight
            self.avg_loss += (loss - self.avg_loss) * weight
        self.closes.append(bar.close)


def _market_signal(event: BarEvent, direction: str, stop: float, name: str) -> Signal:
    return Signal(event.symbol, direction, 'MARKET', event.close, stop, name, event.timestamp)


class RsiPullbackStrategy:
    NAME = 'ResearchRsiPullback'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='H4', tf_fill='H1', threshold=10):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = list(dict.fromkeys((tf_entry, tf_fill)))
        self.threshold = threshold
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 200}

    def reset(self):
        self._prices: dict[str, _RollingPrices] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        if event.symbol not in self._prices:
            self._prices[event.symbol] = _RollingPrices(deque(maxlen=200))
        prices = self._prices[event.symbol]
        prices.update(event)
        if len(prices.closes) < 200:
            return None
        mean = sum(prices.closes) / 200
        total = prices.avg_gain + prices.avg_loss
        rsi = 100 * prices.avg_gain / total if total else 50.0
        stop_distance = 1.5 * sum(prices.true_ranges) / 14
        if event.close > mean and rsi < self.threshold:
            return _market_signal(event, 'BUY', event.close - stop_distance, self.NAME)
        if event.close < mean and rsi > 100 - self.threshold:
            return _market_signal(event, 'SELL', event.close + stop_distance, self.NAME)
        return None


class OpeningCandleStrategy:
    NAME = 'ResearchOpeningCandle'
    ORDER_TYPE = 'MARKET'
    SESSION_ZONE = ZoneInfo('America/New_York')

    def __init__(self, tf_entry='M5', tf_fill='M5'):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = list(dict.fromkeys((tf_entry, tf_fill)))
        self.reset()

    def reset(self):
        self._last_date = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        timestamp = event.timestamp
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        local = timestamp.astimezone(self.SESSION_ZONE)
        if local.weekday() >= 5 or local.time() != time(9, 30) or local.date() in cash_holidays(local.year):
            return None
        if self._last_date.get(event.symbol) == local.date():
            return None
        self._last_date[event.symbol] = local.date()
        if event.close > event.open:
            return _market_signal(event, 'BUY', event.low, self.NAME)
        if event.close < event.open:
            return _market_signal(event, 'SELL', event.high, self.NAME)
        return None


@dataclass
class _DayRange:
    day: object
    open: float
    high: float
    low: float
    previous_range: float = 0.0
    signaled: bool = False


class PriorRangeBreakoutStrategy:
    NAME = 'ResearchPriorRangeBreakout'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='H1', tf_fill='M15', multiplier=0.5):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = list(dict.fromkeys((tf_entry, tf_fill)))
        self.multiplier = multiplier
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 72}

    def reset(self):
        self._session: dict[str, _DayRange] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry or event.timestamp.weekday() >= 5:
            return None
        day = event.timestamp.date()
        session = self._session.get(event.symbol)
        if session is None or session.day != day:
            prior_range = session.high - session.low if session is not None else 0.0
            session = _DayRange(day, event.open, event.high, event.low, prior_range)
            self._session[event.symbol] = session
        session.high = max(session.high, event.high)
        session.low = min(session.low, event.low)
        if session.signaled or not session.previous_range:
            return None
        cutoff = self.multiplier * session.previous_range
        change = event.close - session.open
        if abs(change) <= cutoff:
            return None
        session.signaled = True
        direction = 'BUY' if change > 0 else 'SELL'
        return _market_signal(event, direction, session.open, self.NAME)


class TrendFilteredPriorRangeBreakoutStrategy(PriorRangeBreakoutStrategy):
    NAME = 'ResearchTrendFilteredPriorRangeBreakout'
    TREND_BARS = 120

    def warmup_requirements(self):
        return {self.tf_entry: self.TREND_BARS + 1}

    def reset(self):
        super().reset()
        self._trend: dict[str, deque] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry or event.timestamp.weekday() >= 5:
            return None
        if event.symbol not in self._trend:
            self._trend[event.symbol] = deque(maxlen=self.TREND_BARS)
        closes = self._trend[event.symbol]
        earlier = closes[0] if len(closes) == self.TREND_BARS else None
        closes.append(event.close)
        signal = super().generate_signal(event)
        if signal is None or earlier is None:
            return None
        if ((signal.direction == 'BUY' and event.close > earlier)
                or (signal.direction == 'SELL' and event.close < earlier)):
            return signal
        return None


class TimeSeriesMomentumStrategy:
    NAME = 'ResearchTimeSeriesMomentum'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='D1', tf_fill='H1', lookback=63):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = list(dict.fromkeys((tf_entry, tf_fill)))
        self.lookback = lookback
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: max(self.lookback + 1, 14)}

    def reset(self):
        self._prices: dict[str, _RollingPrices] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        if event.symbol not in self._prices:
            self._prices[event.symbol] = _RollingPrices(deque(maxlen=self.lookback + 1))
        prices = self._prices[event.symbol]
        prices.update(event)
        if len(prices.closes) <= self.lookback or len(prices.true_ranges) < 14:
            return None
        move = event.close - prices.closes[0]
        distance = 2.0 * sum(prices.true_ranges) / 14
        if move > 0:
            return _market_signal(event, 'BUY', event.close - distance, self.NAME)
        if move < 0:
            return _market_signal(event, 'SELL', event.close + distance, self.NAME)
        return None
