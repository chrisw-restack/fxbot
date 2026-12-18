from datetime import datetime, timedelta
import unittest

from models import BarEvent
from research_emafib_extended import Alternate, FIXED, rollover_units, spread_schedule, cost_summary


class EmaFibExtendedTests(unittest.TestCase):
    def test_rollover_dst_and_triple_wednesday(self):
        for month, hour in ((1,22),(7,21)):
            # First Wednesday in January/July 2025 is the 1st/2nd.
            mark = datetime(2025,month,1 if month == 1 else 2,hour)
            minute = timedelta(minutes=1)
            self.assertEqual(rollover_units(mark-minute,mark),0)
            self.assertEqual(rollover_units(mark-minute,mark+minute),3)
            self.assertEqual(rollover_units(mark,mark+timedelta(days=7)),7)
            self.assertEqual(spread_schedule(mark,.1),3.)
            self.assertEqual(spread_schedule(mark+timedelta(minutes=15),.1),1.)

    def test_costs_are_charged_in_r_and_do_not_mutate_trades(self):
        t = dict(symbol='EURUSD',ticket=1,entry_price=1.101,sl=1.1,net_r=1.,
                 open_time=datetime(2025,1,1,21),close_time=datetime(2025,1,1,23))
        costs = cost_summary([t])
        self.assertAlmostEqual(costs['combined']['total_r'],.81)
        self.assertEqual(t['net_r'],1.)

    def test_subhour_clock(self):
        for tf,minutes in (('M15',15),('M30',30)):
            st = Alternate(FIXED,'D1',tf)
            dt = datetime(2020,1,1,10)
            st.generate_signal(BarEvent('EURUSD',tf,dt,1.,1.1,.9,1.,0))
            self.assertEqual(st._h1_close_times['EURUSD'][-1],dt+timedelta(minutes=minutes))

    def test_h4_bias_keeps_daily_volatility(self):
        st = Alternate(FIXED,'H4','H1')
        dt = datetime(2020,1,1)
        for i in range(20):
            t = dt+timedelta(days=i)
            st.generate_signal(BarEvent('EURUSD','D1',t,1.,1.02,.98,1.,0))
            st.generate_signal(BarEvent('EURUSD','H4',t,1.,1.001,.999,1.,0))
        st.generate_signal(BarEvent('EURUSD','H1',t,1.,1.001,.999,1.,0))
        self.assertAlmostEqual(st._d1_atr['EURUSD'],.04)
        self.assertEqual(st._d1_bar_count['EURUSD'],20)
