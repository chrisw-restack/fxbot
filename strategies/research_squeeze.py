"""Volatility compression followed by a directionally confirmed release."""

from collections import deque
from dataclasses import dataclass, field
from math import sqrt

from models import BarEvent, Signal

PERIOD = 20
MID = (PERIOD - 1) / 2
REGRESSION_X = tuple(i - MID for i in range(PERIOD))
REGRESSION_SS = sum(x * x for x in REGRESSION_X)


@dataclass
class _Window:
    bars: deque = field(default_factory=lambda: deque(maxlen=PERIOD))
    true_ranges: deque = field(default_factory=lambda: deque(maxlen=PERIOD))
    momentum: deque = field(default_factory=lambda: deque(maxlen=PERIOD))
    squeezed: bool = False


class SqueezeReleaseStrategy:
    NAME = 'ResearchSqueezeRelease'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='H4', tf_fill='H1', channel_multiplier=1.5):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.channel_multiplier = channel_multiplier
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 40}

    def reset(self):
        self._windows: dict[str, _Window] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        if event.symbol not in self._windows:
            self._windows[event.symbol] = _Window()
        window = self._windows[event.symbol]
        previous = window.bars[-1].close if window.bars else event.open
        true_range = max(event.high - event.low, abs(event.high - previous), abs(event.low - previous))
        window.true_ranges.append(true_range)
        window.bars.append(event)
        if len(window.bars) < PERIOD:
            return None

        closes = [bar.close for bar in window.bars]
        mean = sum(closes) / PERIOD
        donchian_mid = (max(bar.high for bar in window.bars) + min(bar.low for bar in window.bars)) / 2
        window.momentum.append(event.close - (mean + donchian_mid) / 2)
        channel_half_width = self.channel_multiplier * sum(window.true_ranges) / PERIOD
        close_std = sqrt(sum((close - mean) ** 2 for close in closes) / PERIOD)
        squeezed = 2 * close_std < channel_half_width
        fired = window.squeezed and not squeezed
        window.squeezed = squeezed
        if not fired or len(window.momentum) < PERIOD:
            return None

        slope = sum(x * residual for x, residual in zip(REGRESSION_X, window.momentum)) / REGRESSION_SS
        endpoint = sum(window.momentum) / PERIOD + MID * slope
        if endpoint > 0:
            return Signal(event.symbol, 'BUY', 'MARKET', event.close, event.low, self.NAME, event.timestamp)
        if endpoint < 0:
            return Signal(event.symbol, 'SELL', 'MARKET', event.close, event.high, self.NAME, event.timestamp)
        return None
