"""Completed-bar ADX and EMA pullback with a market-entry bracket."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from models import BarEvent, Signal


NEW_YORK = ZoneInfo('America/New_York')


def in_entry_session(symbol: str, close: datetime) -> bool:
    if close.tzinfo is None:
        close = close.replace(tzinfo=timezone.utc)
    local = close.astimezone(NEW_YORK if symbol == 'USA100' else timezone.utc)
    if local.weekday() >= 5 or (local.month, local.day) in ((1, 1), (12, 25)):
        return False
    lower, upper = (10, 15) if symbol == 'USA100' else (8, 16)
    return lower * 60 <= local.hour * 60 + local.minute <= upper * 60


@dataclass
class Trend:
    ema: float | None = None
    true_range: float = 0.0
    plus: float = 0.0
    minus: float = 0.0
    moves: int = 0
    adx: float | None = None
    seed: list[float] = field(default_factory=list)

    def update(self, bar: BarEvent, prior: BarEvent | None):
        self.ema = bar.close if self.ema is None else self.ema + (bar.close - self.ema) * 2 / 21
        if prior is None:
            return
        up, down = bar.high - prior.high, prior.low - bar.low
        plus = up if up > max(down, 0) else 0.0
        minus = down if down > max(up, 0) else 0.0
        tr = max(bar.high - bar.low, abs(bar.high - prior.close), abs(bar.low - prior.close))
        self.moves += 1
        if self.moves <= 14:
            self.true_range += tr
            self.plus += plus
            self.minus += minus
        else:
            self.true_range += tr - self.true_range / 14
            self.plus += plus - self.plus / 14
            self.minus += minus - self.minus / 14
        if self.moves < 14:
            return
        total = self.plus + self.minus
        dx = 100 * abs(self.plus - self.minus) / total if self.true_range > 0 and total > 0 else 0.0
        if self.adx is None:
            self.seed.append(dx)
            if len(self.seed) == 14:
                self.adx = sum(self.seed) / 14
        else:
            self.adx += (dx - self.adx) / 14


@dataclass
class Pullback:
    side: int
    touch_bars_left: int = 10
    confirmation_bars_left: int = 3
    trigger: float | None = None
    stop: float | None = None


@dataclass
class SymbolState:
    previous: BarEvent | None = None
    trend: Trend = field(default_factory=Trend)
    setup: Pullback | None = None
    completed: int = 0


class AdxPullbackStrategy:
    NAME = 'ResearchAdxPullback'
    ORDER_TYPE = 'MARKET'
    TIMEFRAMES = ('H4', 'H1')
    WARMUP_BARS = 120

    def __init__(self, tf_entry='H4', tf_fill='H1', adx_threshold=30):
        self.TIMEFRAMES = (tf_entry, tf_fill)
        hours = {('H4', 'H1'): 4, ('H1', 'M15'): 1}
        if self.TIMEFRAMES not in hours:
            raise ValueError('ADX pullback requires H4/H1 or H1/M15')
        self.duration = timedelta(hours=hours[self.TIMEFRAMES])
        self.adx_threshold = adx_threshold
        self.reset()

    def reset(self):
        self._states: dict[str, SymbolState] = {}

    def warmup_requirements(self):
        return {self.TIMEFRAMES[0]: self.WARMUP_BARS}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.TIMEFRAMES[0]:
            return None
        state = self._states.get(event.symbol)
        if state is None:
            state = self._states[event.symbol] = SymbolState()
        prior, trend = state.previous, state.trend
        previous_adx = trend.adx
        trend.update(event, prior)
        state.previous = event
        state.completed += 1
        if previous_adx is None:
            return None

        setup = state.setup
        if setup is not None:
            signal, confirmed = self._confirm(state, setup, event, prior)
            if confirmed:
                return signal if state.completed >= self.WARMUP_BARS else None

        if state.setup is None and trend.adx > max(self.adx_threshold, previous_adx):
            if trend.plus > trend.minus and event.low > trend.ema:
                state.setup = Pullback(1)
            elif trend.minus > trend.plus and event.high < trend.ema:
                state.setup = Pullback(-1)
        return None

    def _confirm(self, state, setup, event, prior):
        ema = state.trend.ema
        long = setup.side == 1
        extreme = event.low if long else event.high
        first_touch = setup.trigger is None
        if first_touch:
            if setup.side * (state.trend.plus - state.trend.minus) < 0:
                state.setup = None
                return None, False
            touched = extreme <= ema <= event.high if long else event.low <= ema <= extreme
            setup.touch_bars_left -= 1
            if not touched:
                if not setup.touch_bars_left:
                    state.setup = None
                return None, False
            setup.trigger = prior.high if long else prior.low
            setup.stop = extreme
        else:
            setup.stop = min(setup.stop, extreme) if long else max(setup.stop, extreme)
            setup.confirmation_bars_left -= 1

        confirmed = event.close > max(setup.trigger, ema) if long else event.close < min(setup.trigger, ema)
        if confirmed or not setup.confirmation_bars_left:
            state.setup = None
        if not confirmed or not in_entry_session(event.symbol, event.timestamp + self.duration):
            return None, confirmed
        direction = 'BUY' if long else 'SELL'
        return Signal(event.symbol, direction, self.ORDER_TYPE, event.close, setup.stop, self.NAME, event.timestamp), True
