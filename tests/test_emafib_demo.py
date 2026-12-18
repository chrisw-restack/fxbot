import unittest
from live_config import create_live_strategy_specs, live_risk_pct_overrides
from strategies.ema_fib_retracement import EmaFibH4Strategy
from research_emafib_portfolio import Candidate
from models import BarEvent
from datetime import datetime, timedelta


class EmaFibDemoTests(unittest.TestCase):
    def test_demo_membership(self):
        matches = [(s, symbols) for s, symbols in create_live_strategy_specs()
                   if s.NAME == Candidate.NAME]
        self.assertEqual(len(matches), 1)
        strategy, symbols = matches[0]
        self.assertIsInstance(strategy, EmaFibH4Strategy)
        self.assertEqual(symbols, ['EURUSD'])
        self.assertEqual(live_risk_pct_overrides()[strategy.NAME], .0025)
        self.assertEqual(strategy.TIMEFRAMES, Candidate().TIMEFRAMES)

    def test_bias_and_atr_are_separate(self):
        demo = EmaFibH4Strategy()
        research = Candidate()
        for i in range(120):
            for tf in ['H1', 'H4', 'D1']:
                if i % {'H1': 1, 'H4': 4, 'D1': 24}[tf]:
                    continue
                p = 1.1 + i * .0001
                bar = BarEvent('EURUSD', tf, datetime(2026,1,1)+timedelta(hours=i),
                               p, p+.001, p-.001, p, 100)
                self.assertEqual(demo.generate_signal(bar), research.generate_signal(bar))
        self.assertEqual(demo._d1_bar_count['EURUSD'], 30)
        self.assertEqual(len(demo._d1_tr_window['EURUSD']), 5)
        for field in vars(demo):
            self.assertEqual(getattr(demo,field), getattr(research,field), field)
