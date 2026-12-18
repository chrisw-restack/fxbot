"""Gold and Nasdaq follow-up to the existing EBP Limit research."""

from models import BarEvent, Signal
from strategies.ebp_limit import EbpLimitStrategy


class CfdEbpLimitStrategy(EbpLimitStrategy):
    def __init__(self, tf_entry='H4', tf_fill='H1', range_bps=50, pip_sizes=None, spread_prices=None):
        super().__init__(tf=tf_entry, entry_pct=0.382, tp_r=2.0, tf_trend='D1',
                         ema_fast=10, ema_slow=20, pip_sizes=pip_sizes)
        self.TIMEFRAMES = list(dict.fromkeys(('D1', tf_entry, tf_fill)))
        self.NAME = 'ResearchCfdEbpLimit'
        self.range_bps = range_bps
        self.spread_prices = spread_prices or {}
        self.nonlimit_proposals = 0

    def reset(self):
        super().reset()
        self.nonlimit_proposals = 0

    def warmup_requirements(self):
        return {'D1': 60, self.tf: 2}

    def generate_signal(self, event: BarEvent) -> Signal | None:
        if event.timeframe == self.tf:
            pip = self.pip_sizes[event.symbol]
            self.min_range_pips = event.close * self.range_bps / (10_000 * pip)
            self.max_sl_pips = event.close * 0.01 / pip
        elif event.timeframe != self.tf_trend:
            return None
        signal = super().generate_signal(event)
        if signal is not None and signal.direction != 'CANCEL':
            ask = event.close + self.spread_prices.get(event.symbol, 0.0)
            is_limit = signal.entry_price <= ask if signal.direction == 'BUY' else signal.entry_price >= event.close
            if not is_limit:
                self.nonlimit_proposals += 1
                self.notify_signal_rejected(event.symbol)
                return None
            signal.timestamp = event.timestamp  # Release deferred replacements at the current close.
        return signal

    def notify_signal_rejected(self, symbol):
        self.notify_loss(symbol)
        self._pending_signal[symbol] = None

    def notify_win(self, symbol):
        self.notify_loss(symbol)
