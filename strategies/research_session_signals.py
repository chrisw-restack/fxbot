"""Completed-bar session signals for the historical CFD study."""

from collections import deque
from dataclasses import dataclass, field
from datetime import date, time, timedelta, timezone
from statistics import fmean, pstdev
from zoneinfo import ZoneInfo

from models import BarEvent, Signal
from strategies.us_cash_calendar import cash_holidays


def _utc(stamp):
    return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)


@dataclass
class _Atr:
    previous_close: float | None = None
    values: deque = field(default_factory=lambda: deque(maxlen=14))

    def update(self, bar):
        previous = bar.open if self.previous_close is None else self.previous_close
        self.values.append(max(bar.high - bar.low, abs(bar.high - previous), abs(bar.low - previous)))
        self.previous_close = bar.close

    def stop(self, price, direction, multiplier):
        distance = multiplier * sum(self.values) / 14
        return price - distance if direction == 'BUY' else price + distance


def _cash_close(day):
    # The Friday after Thanksgiving and cash-open July 3 / December 24 sessions.
    after_thanksgiving = day.month == 11 and day.weekday() == 4 and 23 <= day.day <= 29
    early_close = after_thanksgiving or (day.month, day.day) in ((7, 3), (12, 24))
    return 13 * 60 if early_close else 16 * 60


def _previous_cash_session(day):
    day -= timedelta(days=1)
    while day.weekday() >= 5 or day in cash_holidays(day.year):
        day -= timedelta(days=1)
    return day


def _next_cash_session(day):
    day += timedelta(days=1)
    while day.weekday() >= 5 or day in cash_holidays(day.year):
        day += timedelta(days=1)
    return day


@dataclass
class _CashWindow:
    atr: _Atr = field(default_factory=_Atr)
    day: date | None = None
    previous_close_day: date | None = None
    previous_close: float | None = None
    first_bar_seen: bool = False
    morning_return: float | None = None


class ClosingMomentumStrategy:
    NAME = 'ResearchClosingMomentum'
    ORDER_TYPE = 'MARKET'
    NY = ZoneInfo('America/New_York')

    def __init__(self, tf_entry='M15', tf_fill='M5', threshold_bps=15):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.threshold = threshold_bps / 10_000
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 192}

    def reset(self):
        self._state: dict[str, _CashWindow] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        if event.symbol not in self._state:
            self._state[event.symbol] = _CashWindow()
        state = self._state[event.symbol]
        state.atr.update(event)
        local = _utc(event.timestamp).astimezone(self.NY)
        day = local.date()
        if day.weekday() >= 5 or day in cash_holidays(day.year):
            return None
        if day != state.day:
            state.day = day
            state.first_bar_seen = False
            state.morning_return = None
        opening_minute = local.hour * 60 + local.minute
        close_minute = _cash_close(day)
        if opening_minute + 15 == close_minute:
            state.previous_close_day = day
            state.previous_close = event.close
        if opening_minute == 9 * 60 + 30:
            state.first_bar_seen = True
        if (opening_minute == 9 * 60 + 45 and state.first_bar_seen
                and state.previous_close_day == _previous_cash_session(day)):
            state.morning_return = event.close / state.previous_close - 1
        if (close_minute != 16 * 60 or opening_minute != 15 * 60 + 15 or state.morning_return is None
                or abs(state.morning_return) <= self.threshold or len(state.atr.values) < 14):
            return None
        side = 'BUY' if state.morning_return > 0 else 'SELL'
        stop = state.atr.stop(event.close, side, 1.25)
        return Signal(event.symbol, side, 'MARKET', event.close, stop, self.NAME, event.timestamp)


class LocalCurrencyHoursStrategy:
    NAME = 'ResearchLocalCurrencyHours'
    ORDER_TYPE = 'MARKET'
    SESSIONS = {
        'EUR': (ZoneInfo('Europe/Berlin'), time(8)), 'GBP': (ZoneInfo('Europe/London'), time(8)),
        'CHF': (ZoneInfo('Europe/Zurich'), time(8)), 'USD': (ZoneInfo('America/New_York'), time(9)),
        'CAD': (ZoneInfo('America/Toronto'), time(9)), 'JPY': (ZoneInfo('Asia/Tokyo'), time(9)),
        'AUD': (ZoneInfo('Australia/Sydney'), time(9)), 'NZD': (ZoneInfo('Pacific/Auckland'), time(9)),
    }

    def __init__(self, tf_entry='H1', tf_fill='M15', stop_atr=1.5):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.stop_atr = stop_atr
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 14}

    def reset(self):
        self._atr: dict[str, _Atr] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        base, quote = event.symbol[:3], event.symbol[3:]
        if base not in self.SESSIONS or quote not in self.SESSIONS:
            return None
        atr = self._atr.get(event.symbol)
        if atr is None:
            atr = self._atr[event.symbol] = _Atr()
        atr.update(event)
        if len(atr.values) < 14:
            return None

        clock = _utc(event.timestamp) + timedelta(hours=1)
        base_zone, base_clock = self.SESSIONS[base]
        quote_zone, quote_clock = self.SESSIONS[quote]
        local_base = clock.astimezone(base_zone)
        local_quote = clock.astimezone(quote_zone)
        sell = local_base.weekday() < 5 and local_base.time() == base_clock
        buy = local_quote.weekday() < 5 and local_quote.time() == quote_clock
        if buy == sell:
            return None
        side = 'BUY' if buy else 'SELL'
        stop = atr.stop(event.close, side, self.stop_atr)
        return Signal(event.symbol, side, 'MARKET', event.close, stop, self.NAME, event.timestamp)


class MonthTurnStrategy:
    NAME = 'ResearchMonthTurn'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='D1', tf_fill='H1', opening_sessions=3):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.opening_sessions = opening_sessions
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 14}

    def reset(self):
        self._atr: dict[str, _Atr] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        atr = self._atr.get(event.symbol)
        if atr is None:
            atr = self._atr[event.symbol] = _Atr()
        atr.update(event)
        day = event.timestamp.date()
        if day.weekday() >= 5 or day in cash_holidays(day.year) or len(atr.values) < 14:
            return None

        entry_day = _next_cash_session(day)
        if _next_cash_session(entry_day).month == entry_day.month:
            first = entry_day.replace(day=1) - timedelta(days=1)
            for _ in range(self.opening_sessions):
                first = _next_cash_session(first)
            if entry_day > first:
                return None
        stop = atr.stop(event.close, 'BUY', 0.75)
        return Signal(event.symbol, 'BUY', 'MARKET', event.close, stop, self.NAME, event.timestamp)


@dataclass
class _DailyShock:
    atr: _Atr = field(default_factory=_Atr)
    returns: deque = field(default_factory=lambda: deque(maxlen=60))


class DailyShockReversalStrategy:
    NAME = 'ResearchDailyShockReversal'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='D1', tf_fill='H1', deviations=2.0):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.deviations = deviations
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 60}

    def reset(self):
        self._states: dict[str, _DailyShock] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry or event.timestamp.weekday() >= 5:
            return None
        state = self._states.get(event.symbol)
        if state is None:
            state = self._states[event.symbol] = _DailyShock()
        state.atr.update(event)
        change = event.close / event.open - 1
        excess = width = 0.0
        if len(state.returns) == state.returns.maxlen:
            excess = change - fmean(state.returns)
            width = self.deviations * pstdev(state.returns)
        state.returns.append(change)
        if width <= 0 or abs(excess) <= width:
            return None
        side = 'SELL' if excess > 0 else 'BUY'
        return Signal(event.symbol, side, 'MARKET', event.close, state.atr.stop(event.close, side, 1.0),
                      self.NAME, event.timestamp)


@dataclass
class _ShockSession:
    atr: _Atr = field(default_factory=_Atr)
    daily_returns: deque = field(default_factory=lambda: deque(maxlen=60))
    date: date | None = None
    opening: float = 0.0


class SameDayShockStrategy:
    NAME = 'ResearchSameDayShock'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='H1', tf_fill='M15', deviations=2.0):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = ['D1', tf_entry, tf_fill]
        self.deviations = deviations
        self.reset()

    def warmup_requirements(self):
        return {'D1': 60, self.tf_entry: 14}

    def reset(self):
        self._states: dict[str, _ShockSession] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe not in ('D1', self.tf_entry) or event.timestamp.weekday() >= 5:
            return None
        state = self._states.get(event.symbol)
        if state is None:
            state = self._states[event.symbol] = _ShockSession()
        if event.timeframe == 'D1':
            state.daily_returns.append(event.close / event.open - 1)
            return None
        state.atr.update(event)
        day = event.timestamp.date()
        if state.date != day:
            state.date = day
            state.opening = event.open
        if (event.timestamp.time() != time(15) or len(state.atr.values) < 14
                or len(state.daily_returns) < state.daily_returns.maxlen):
            return None
        width = self.deviations * pstdev(state.daily_returns)
        excess = event.close / state.opening - 1 - fmean(state.daily_returns)
        if width <= 0 or abs(excess) <= width:
            return None
        side = 'BUY' if excess > 0 else 'SELL'
        return Signal(event.symbol, side, 'MARKET', event.close, state.atr.stop(event.close, side, 1.0),
                      self.NAME, event.timestamp)


class TimedBracketStrategy:
    NAME = 'ResearchTimedBracket'
    ORDER_TYPE = 'MARKET'
    NY = ZoneInfo('America/New_York')

    def __init__(self, tf_entry='H1', tf_fill='M15', entry_minutes=120, direction='BUY'):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.entry_minutes = entry_minutes
        self.duration = timedelta(minutes={'H1': 60, 'M15': 15}[tf_entry])
        self.direction = direction
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 14}

    def reset(self):
        self._atr: dict[str, _Atr] = {}

    def _closed_local(self, event):
        return (_utc(event.timestamp) + self.duration).astimezone(self.NY)

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        atr = self._atr.get(event.symbol)
        if atr is None:
            atr = self._atr[event.symbol] = _Atr()
        atr.update(event)
        closed = self._closed_local(event)
        if (closed.weekday() >= 5 or closed.date() in cash_holidays(closed.year)
                or closed.hour * 60 + closed.minute != self.entry_minutes or len(atr.values) < 14):
            return None
        return Signal(event.symbol, self.direction, 'MARKET', event.close,
                      atr.stop(event.close, self.direction, 1.0), self.NAME, event.timestamp)


class CashSelloffOvernightStrategy(TimedBracketStrategy):
    NAME = 'ResearchCashSelloffOvernight'

    def __init__(self, tf_entry='H1', tf_fill='M15', threshold_bps=15):
        super().__init__(tf_entry, tf_fill, entry_minutes=120)
        self.threshold = threshold_bps / 10_000

    def reset(self):
        super().reset()
        self._cash_returns: dict[str, tuple[date, float]] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        closed = self._closed_local(event)
        day = closed.date()
        if (closed.time() == time(16) and day.weekday() < 5 and day not in cash_holidays(day.year)
                and _cash_close(day) == 16 * 60):
            self._cash_returns[event.symbol] = (day, event.close / event.open - 1)
        signal = super().generate_signal(event)
        if signal is None:
            return None
        prior = self._cash_returns.get(event.symbol)
        if prior is None or prior[0] != _previous_cash_session(day) or prior[1] >= -self.threshold:
            return None
        return signal


@dataclass
class _SessionPrices:
    atr: _Atr = field(default_factory=_Atr)
    previous_bar: BarEvent | None = None


class WeekendGapReversalStrategy:
    NAME = 'ResearchWeekendGapReversal'
    ORDER_TYPE = 'MARKET'

    def __init__(self, tf_entry='H1', tf_fill='M15', gap_atr=0.75):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.gap_atr = gap_atr
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 14}

    def reset(self):
        self._states: dict[str, _SessionPrices] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        state = self._states.get(event.symbol)
        if state is None:
            state = self._states[event.symbol] = _SessionPrices()
        previous = state.previous_bar
        before = sum(state.atr.values) / 14 if len(state.atr.values) == 14 else 0.0
        state.atr.update(event)
        state.previous_bar = event
        if not before or previous.timestamp.weekday() != 4 or event.timestamp.weekday() not in (6, 0):
            return None
        pause = event.timestamp - previous.timestamp
        if not timedelta(hours=45) <= pause <= timedelta(hours=80):
            return None
        gap = event.open - previous.close
        if abs(gap) <= self.gap_atr * before:
            return None
        if gap > 0 and event.close > previous.close:
            direction, stop = 'SELL', event.high + before / 4
        elif gap < 0 and event.close < previous.close:
            direction, stop = 'BUY', event.low - before / 4
        else:
            return None
        return Signal(event.symbol, direction, 'MARKET', event.close, stop, self.NAME, event.timestamp)


class LondonFixReversalStrategy:
    NAME = 'ResearchLondonFixReversal'
    ORDER_TYPE = 'MARKET'
    LONDON = ZoneInfo('Europe/London')

    def __init__(self, tf_entry='H1', tf_fill='M15', threshold_bps=2):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = [tf_entry, tf_fill]
        self.threshold = threshold_bps / 10_000
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 2}

    def reset(self):
        self._previous: dict[str, BarEvent] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        previous = self._previous.get(event.symbol)
        self._previous[event.symbol] = event
        stamp = _utc(event.timestamp).astimezone(self.LONDON)
        if (stamp.weekday() >= 5 or stamp.time() != time(15) or previous is None
                or event.timestamp - previous.timestamp != timedelta(hours=1)):
            return None
        prior_move = event.close / previous.open - 1
        usd_strength = prior_move if event.symbol.startswith('USD') else -prior_move
        if usd_strength <= self.threshold:
            return None
        direction = 'SELL' if event.symbol.startswith('USD') else 'BUY'
        distance = (max(previous.high, event.high) - min(previous.low, event.low)) / 2
        stop = event.close - distance if direction == 'BUY' else event.close + distance
        return Signal(event.symbol, direction, 'MARKET', event.close, stop, self.NAME, event.timestamp)


class TokyoFixReversalStrategy:
    NAME = 'ResearchTokyoFixReversal'
    ORDER_TYPE = 'MARKET'
    TOKYO = ZoneInfo('Asia/Tokyo')

    def __init__(self, tf_entry='M5', tf_fill='M5', threshold_bps=2):
        self.tf_entry = tf_entry
        self.TIMEFRAMES = list(dict.fromkeys((tf_entry, tf_fill)))
        self.threshold = threshold_bps / 10_000
        self.reset()

    def warmup_requirements(self):
        return {self.tf_entry: 24}

    def reset(self):
        self._window: dict[str, deque] = {}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe != self.tf_entry:
            return None
        if event.symbol not in self._window:
            self._window[event.symbol] = deque(maxlen=24)
        window = self._window[event.symbol]
        window.append(event)
        stamp = _utc(event.timestamp).astimezone(self.TOKYO)
        if (stamp.weekday() >= 5 or stamp.time() != time(9, 50) or len(window) != 24
                or event.timestamp - window[0].timestamp != timedelta(minutes=115)):
            return None
        prior_move = event.close / window[0].open - 1
        usd_strength = prior_move if event.symbol.startswith('USD') else -prior_move
        if usd_strength <= self.threshold:
            return None
        direction = 'SELL' if event.symbol.startswith('USD') else 'BUY'
        distance = (max(bar.high for bar in window) - min(bar.low for bar in window)) / 2
        stop = event.close - distance if direction == 'BUY' else event.close + distance
        return Signal(event.symbol, direction, 'MARKET', event.close, stop, self.NAME, event.timestamp)
