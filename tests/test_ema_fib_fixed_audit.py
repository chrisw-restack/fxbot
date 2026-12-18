from datetime import datetime,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit_emafib_execution import Candidate,FridayCutoff,fill_price,rounded,subtype
from models import BarEvent
from research_emafib_fixed_wf import retention
from utils.strategy_state import StrategyCheckpoint


class FixedAuditTests(unittest.TestCase):
    def test_retention_requires_profitable_training(self):
        self.assertIsNone(retention(-1,.4))
        self.assertIsNone(retention(0,.4))
        self.assertEqual(retention(.4,-.2),-.5)

    def test_ask_trigger_and_gap(self):
        bar = BarEvent('EURUSD','M5',datetime(2025,1,1),1.1,1.1005,1.0999,1.1002,1)
        order = dict(direction='BUY',pending_type='LIMIT',entry_price=1.1)
        self.assertIsNone(fill_price(order,bar,.0002))
        order.update(direction='SELL',entry_price=1.0998)
        self.assertAlmostEqual(fill_price(order,bar,.0002),1.1)
        self.assertEqual(subtype('BUY',1.1001,1.1,.0002),'LIMIT')
        self.assertEqual(rounded(1.100128),1.10013)

    def test_friday_only_cancels_unfilled(self):
        for state in ['OPEN','PENDING']:
            st = FridayCutoff()
            st.sync_order_state(dict(symbol='EURUSD',ticket=22,entry_price=1.1,direction='BUY',
                                     state=state,attempt_id='x',setup_id='setup'))
            bar = BarEvent('EURUSD','H1',datetime(2025,1,3,19),1.1,1.102,1.099,1.1,1)
            sig = st.generate_signal(bar)
            if state=='OPEN':
                self.assertIsNone(sig)
            else:
                self.assertEqual(sig.direction,'CANCEL')
                self.assertEqual(sig.attempt_id,'x')

    def test_daily_range_reset_and_checkpoint(self):
        st = Candidate()
        with TemporaryDirectory() as folder:
            def checkpoint(x):
                return StrategyCheckpoint(Path(folder)/'check.json',[(x,['EURUSD'])],{'offline':True})
            writer = checkpoint(st)
            for i in range(25):
                dt = datetime(2020,1,1)+timedelta(days=i)
                for tf,delta in [('H4',.001),('D1',.01)]:
                    st.generate_signal(BarEvent('EURUSD',tf,dt,1.1,1.1+delta,1.1-delta,1.1,0))
            self.assertAlmostEqual(st._d1_atr['EURUSD'],.02)
            writer.save({('EURUSD','D1'):dt})
            fresh = Candidate()
            self.assertEqual(checkpoint(fresh).load(),{('EURUSD','D1'):dt})
            self.assertEqual(vars(st),vars(fresh))
            st.reset()
            self.assertEqual(vars(st),vars(Candidate()))
