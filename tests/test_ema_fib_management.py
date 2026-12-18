from datetime import datetime, timedelta
import unittest

from execution.simulated_execution import SimulatedExecution
from models import BarEvent
from research_emafib_management import manage, account


class ExitTests(unittest.TestCase):
    def setUp(self):
        self.dt = datetime(2022,5,10,9)
        self.pos = dict(symbol='EURUSD',direction='BUY',entry_price=1.1,sl=1.099,tp=1.106,
                        lot_size=.1,initial_risk=10.,ticket=1,strategy_name='EmaFibRetracement',
                        open_time=self.dt,signal_time=self.dt)
        self.ex = SimulatedExecution(10000,spread_pips=0,commission_per_lot=0)

    def step(self,h,l,c=1.1,intrabar=False,o=1.1):
        bar = BarEvent('EURUSD','M5',self.dt,o,h,l,c,0)
        self.dt += timedelta(minutes=5)
        return self.ex._check_sl_tp(self.pos,bar,intrabar)

    def test_partial_then_stop(self):
        manage(self.ex,'partial2',False)
        self.assertIsNone(self.step(1.1021,1.0995))
        t = self.step(1.1001,1.0989)
        self.assertAlmostEqual(t['net_r'],.5)
        self.assertEqual(t['result'],'WIN')

    def test_partial_then_target_with_volume_rounding(self):
        self.pos.update(lot_size=.03,initial_risk=3.)
        manage(self.ex,'partial3',False)
        t = self.step(1.1061,1.0999)
        self.assertAlmostEqual(t['partial'],1/3)
        self.assertAlmostEqual(t['net_r'],5.)

    def test_stop_first_and_no_prefill_credit(self):
        manage(self.ex,'partial2',False)
        self.assertIsNone(self.step(1.105,1.0995,intrabar=True))
        self.assertNotIn('banked',self.pos)
        self.assertAlmostEqual(self.step(1.103,1.098)['net_r'],-1.)

    def test_trail_only_from_next_bar_and_gap(self):
        manage(self.ex,'trail3',False)
        self.assertIsNone(self.step(1.1035,1.0995,1.103))
        self.assertAlmostEqual(self.pos['sl'],1.1015)
        t = self.step(1.102,1.1,1.1001,o=1.1005)
        self.assertAlmostEqual(t['net_r'],.5)
        self.assertAlmostEqual(t['sl'],1.099)

    def test_short_uses_ask(self):
        self.pos.update(direction='SELL',sl=1.101,tp=1.094)
        self.ex._spread_pips = 2.
        manage(self.ex,'trail4',False)
        self.assertIsNone(self.step(1.1001,1.0959))
        self.assertEqual(self.pos['sl'],1.101)
        self.assertIsNone(self.step(1.1001,1.0955))
        self.assertAlmostEqual(self.pos['sl'],1.0977)

    def test_account_peak_includes_starting_cash(self):
        self.assertAlmostEqual(account([{'pnl':-250},{'pnl':500}])['dd_pct'],2.5)
