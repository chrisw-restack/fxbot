from datetime import datetime
from unittest import TestCase

import pandas as pd

from audit_strategy_research import stream_stats
from models import BarEvent
from research_strategy_session import CostedExecution, MarkedEquity, SLIPPAGE


class StrategySessionCoverageTests(TestCase):
    def test_liquid_grid_uses_the_study_start_even_after_later_gaps(self):
        stamps = pd.to_datetime(['2012-01-03 14:00', '2013-04-03 16:00', '2013-04-03 17:00'])
        frame = pd.DataFrame(index=stamps)
        result = stream_stats(frame, 'H1', 'EURUSD', pd.Timestamp('2012-01-01'), pd.Timestamp('2014-01-01'))
        by_year = result['regular_hours']['by_year']
        self.assertEqual(set(by_year), {2012, 2013})
        self.assertEqual(by_year[2012]['expected'] - by_year[2012]['missing'], 1)


class StrategySessionCostsTests(TestCase):
    def setUp(self):
        self.start = datetime(2024, 1, 3, 20)
        self.execution = CostedExecution(10_000, 'EURUSD', 2, self.start, datetime(2024, 1, 5))

    def bar(self, hour, open_price, high, low, close):
        return BarEvent('EURUSD', 'H1', self.start.replace(hour=hour), open_price, high, low, close, 1.0)

    def enter(self, direction, stop, target):
        opening = self.bar(21, 1.20, 1.201, 1.199, 1.20)
        self.execution.configure_timeframes([opening])
        self.execution.place_order('EURUSD', direction, 'MARKET', 1.20, 0.1, stop, target,
                                   'test', entry_timeframe='H1', signal_time=self.start)
        self.assertEqual(self.execution.check_fills(opening), [])
        return self.execution.get_open_positions()[0]

    def test_long_stop_gap_slippage_and_triple_rollover_enter_net_r(self):
        position = self.enter('BUY', 1.19, 1.22)
        slip = SLIPPAGE['EURUSD'] * 0.0001
        self.assertAlmostEqual(position['entry_price'], 1.20 + self.execution._spread_price('EURUSD') + slip)
        self.assertEqual(position['funding_days'], 3)
        self.assertAlmostEqual(position['funding_usd'], 0.1 * 100_000 * 1.20 * 0.08 * 3 / 360)
        self.assertLess(self.execution.get_equity(), self.execution.get_account_balance())
        trade, = self.execution.check_fills(self.bar(22, 1.188, 1.190, 1.187, 1.189))
        self.assertAlmostEqual(trade['exit_price'], 1.188 - slip)
        self.assertAlmostEqual(trade['pnl'], (trade['exit_price'] - trade['entry_price']) * 10_000
                               - 0.7 - position['funding_usd'])
        self.assertAlmostEqual(trade['net_r'], trade['pnl'] / trade['initial_risk'])
        self.assertEqual(trade['net_r'], trade['r_multiple'])

    def test_short_limit_target_uses_executable_ask_and_has_no_exit_slippage(self):
        position = self.enter('SELL', 1.21, 1.18)
        self.assertAlmostEqual(position['entry_price'], 1.20 - SLIPPAGE['EURUSD'] * 0.0001)
        trade, = self.execution.check_fills(self.bar(22, 1.19, 1.195, 1.17, 1.18))
        self.assertEqual(trade['exit_price'], position['tp'])
        self.assertEqual(trade['stop_slippage_price'], 0.0)

    def test_drawdown_uses_peak_from_prior_fold(self):
        equity = MarkedEquity(10_000)
        equity.mark('fold 1 peak', 11_000)
        equity.mark('fold 1 end', 10_000)
        equity.mark('fold 2 start', 10_000)
        equity.mark('fold 2 trough', 8_500)
        self.assertAlmostEqual(equity.drawdown, (11_000 - 8_500) / 11_000 * 100)

    def test_boundary_deducts_rollover_even_without_another_quote(self):
        opening = self.bar(20, 1.20, 1.201, 1.199, 1.20)
        self.execution.configure_timeframes([opening])
        self.execution.place_order('EURUSD', 'BUY', 'MARKET', 1.20, 0.1, 1.19, 1.22, 'test')
        self.assertEqual(self.execution.check_fills(opening), [])
        before = self.execution.get_equity()
        cutoff = self.start.replace(hour=23)
        after = self.execution.mark_boundary(cutoff)
        self.assertAlmostEqual(before - after, 0.1 * 100_000 * 1.20 * 0.08 * 3 / 360)
        self.assertEqual(after, self.execution.mark_boundary(cutoff))

    def test_limit_uses_ask_quote_and_keeps_its_opening_price(self):
        earlier = self.bar(20, 1.21, 1.211, 1.209, 1.21)
        self.execution.configure_timeframes([earlier])
        self.execution.check_fills(earlier)
        ticket = self.execution.place_order('EURUSD', 'BUY', 'PENDING', 1.20, 0.1, 1.19, 1.22, 'test')
        self.assertTrue(ticket)
        filled = self.bar(21, 1.198, 1.203, 1.197, 1.202)
        self.execution.check_fills(filled)
        position, = self.execution.get_open_positions()
        self.assertAlmostEqual(position['entry_price'], 1.198 + self.execution._spread_price('EURUSD'))
        self.assertEqual(position['pending_type'], 'LIMIT')

    def test_limit_gap_through_stop_rejects_bracket(self):
        earlier = self.bar(20, 1.21, 1.211, 1.209, 1.21)
        self.execution.configure_timeframes([earlier])
        self.execution.check_fills(earlier)
        ticket = self.execution.place_order('EURUSD', 'BUY', 'PENDING', 1.20, 0.1, 1.19, 1.22, 'test')
        self.assertTrue(ticket)
        gap = self.bar(21, 1.188, 1.201, 1.187, 1.199)
        self.assertEqual(self.execution.check_fills(gap), [])
        self.assertFalse(self.execution.get_open_positions())
        rejected, = self.execution.take_rejected_orders()
        self.assertEqual(rejected['rejection_reason'], 'opening_quote_through_limit_stop')
