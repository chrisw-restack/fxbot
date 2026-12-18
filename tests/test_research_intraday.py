from datetime import datetime, timedelta
from unittest import TestCase

from execution.simulated_execution import SimulatedExecution
from models import BarEvent
from strategies.research_frankfurt_fix import FrankfurtFixStrategy
from strategies.research_hikkake import HikkakeStrategy


class HikkakeTests(TestCase):
    def test_signal_awaits_a_close_and_preserves_confirmation_bar_extreme(self):
        strategy = HikkakeStrategy('H1', 'M15')
        start = datetime(2025, 1, 6, 8)
        quotes = [(1.10, 1.12, 1.09, 1.11), (1.11, 1.115, 1.10, 1.11),
                  (1.104, 1.11, 1.095, 1.105), (1.105, 1.119, 1.094, 1.112),
                  (1.112, 1.125, 1.093, 1.117)]
        signals = [strategy.generate_signal(BarEvent('EURUSD', 'H1', start + timedelta(hours=i), *ohlc, 1))
                   for i, ohlc in enumerate(quotes)]
        self.assertEqual(signals[:4], [None] * 4)
        self.assertEqual(signals[-1].direction, 'BUY')
        self.assertEqual(signals[-1].stop_loss, 1.093)


class FrankfurtFixTests(TestCase):
    def signals(self, clock):
        strategy = FrankfurtFixStrategy()
        signals = []
        for i in range(15):
            stamp = clock - timedelta(minutes=(15-i)*15)
            quote = 1.12 - i*0.0003
            signal = strategy.generate_signal(BarEvent('EURUSD', 'M15', stamp, quote, quote+.0001,
                                                       quote-.0004, quote-.0002, 1))
            if signal is not None:
                signals.append(signal)
        return signals

    def test_benchmark_clock_uses_the_2016_change_and_frankfurt_dst(self):
        before, = self.signals(datetime(2015, 6, 30, 12, 15))
        after, = self.signals(datetime(2016, 7, 1, 12))
        self.assertEqual((before.direction, after.direction), ('BUY', 'BUY'))
        self.assertLess(after.stop_loss, after.entry_price)
        self.assertEqual(self.signals(datetime(2016, 6, 30, 12)), [])
        self.assertEqual(self.signals(datetime(2024, 3, 29, 13)), [])


class ResearchVolumeTests(TestCase):
    def test_market_gap_checks_instrument_minimum_before_filling(self):
        execution = SimulatedExecution(10_000, volume_limits={'USA100': {'step': .1, 'minimum': .1, 'maximum': 100}})
        stamp = datetime(2025, 1, 6, 13)
        opening = BarEvent('USA100', 'H1', stamp, 1400, 1410, 1395, 1401, 1)
        execution.configure_timeframes([opening])
        execution.place_order('USA100', 'BUY', 'MARKET', 1000, .2, 750, 1500,
                              'test', signal_time=stamp, risk_budget=50)
        self.assertEqual(execution.check_fills(opening), [])
        rejected, = execution.take_rejected_orders()
        self.assertEqual(rejected['lot_size'], 0)
        self.assertEqual(execution.get_open_positions(), [])
