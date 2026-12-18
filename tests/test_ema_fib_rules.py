import unittest
from types import SimpleNamespace

import numpy as np

from research_emafib_rules import masks, pivots, WINNER


class EntryRuleTests(unittest.TestCase):
    def test_wick_is_not_a_break_and_confirmation_is_delayed(self):
        h = np.array([1, 4, 2, 5, 2, 6, 1])
        close = np.array([1, 3, 1, 4, 1, 5.5, 1])
        anchor, broken = pivots(h, close, 1)
        self.assertEqual(anchor.tolist(), [-1, -1, 1, 1, 3, 3, 5])
        self.assertEqual(broken.tolist(), [False]*6 + [True])

    def test_no_retroactive_break_on_later_closes(self):
        h = np.array([1, 4, 2, 6, 5, 4])
        _, broken = pivots(h, np.array([1, 3, 1, 3, 5, 4]), 1)
        self.assertFalse(broken.any())

    def test_exact_touch_or_market_through_entry_blocks_fresh_limit(self):
        sample = SimpleNamespace(s='EURUSD', c=np.array([1.1, 1.1, 1., .9, .9, 1.1]))
        state = dict(buy=np.array([True]*3 + [False]*3), idx=np.arange(1,7),
                     high=np.full(6, 1.5), low=np.full(6, .5),
                     lows=np.array([1., .9999, 1., .8, .8, .8]),
                     highs=np.array([1.2, 1.2, 1.2, .99, 1., .99]),
                     ordered=np.ones(6, bool))
        state['break'] = np.ones(6, bool)
        key = (*WINNER[:3], .5, *WINNER[4:])
        sample.c[2] = .9998
        result = masks(sample, state, key, True)
        self.assertEqual(result['fresh'].tolist(), [True, False, False, True, False, False])
