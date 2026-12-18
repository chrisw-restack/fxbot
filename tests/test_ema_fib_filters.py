from datetime import datetime
import unittest
import numpy as np

from research_emafib_filters import RULES, PRIMARY, accepts, choose, schedule
from research_emafib_extended import spread_schedule
import config


class EmaFibFiltersTests(unittest.TestCase):
    def test_session_boundaries_and_separate_conditions(self):
        self.assertEqual(len(PRIMARY),33)
        self.assertEqual(len(RULES),48)
        self.assertTrue(accepts('vol_relative_1.5',12,.1,0,200,1.5))
        self.assertFalse(accepts('vol_relative_1.5',12,.1,0,80,1.51))
        self.assertEqual(accepts('session_9_19',np.array([8,9,18,19]),0,0,200).tolist(),
                         [False,True,True,False])
        self.assertTrue(accepts('trend_h1_0.11',20,.11,0,200))
        self.assertFalse(accepts('trend_h4_0.1',12,.15,.09,70))
        self.assertTrue(accepts('vol_cap_110',12,.1,0,110))
        self.assertFalse(accepts('vol_cap_110',12,.1,0,110.01))
        self.assertTrue(accepts('vol_floor_55',12,.1,0,55))

    def test_schedule_matches_scalar_including_rollover(self):
        times = [datetime(2025,m,12,h,i) for m in [1,3,7,11] for h in range(24) for i in [0,15,45]]
        np.testing.assert_array_equal(schedule(times),[spread_schedule(t,config.BACKTEST_SPREAD_PIPS['EURUSD'])
                                                      for t in times])

    def test_selection_checks_both_cost_models(self):
        def row(r,dd,losses):
            return dict(total_r=r,max_dd_r=dd,max_loss_streak=losses)
        base = row(100,12,10)
        rows = dict(base=dict(standard=base,stress=base),
                    fewer=dict(standard=row(89,5,5),stress=row(99,5,5)),
                    worse=dict(standard=base,stress=row(120,7,11)))
        self.assertEqual(choose(rows),'base')
        rows['okay'] = dict(standard=base,stress=row(90,10,10))
        self.assertEqual(choose(rows),'okay')
