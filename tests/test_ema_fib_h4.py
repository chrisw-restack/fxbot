import io
import sys
import unittest

from research_emafib_h4 import FIXED, LEADER, grid


class H4ResearchTests(unittest.TestCase):
    def test_neighbour_grid(self):
        from research_emafib_neighbours import grid as neighbours
        keys = list(neighbours())
        self.assertEqual(len(keys),231)
        self.assertEqual(len(set(keys)),231)
        self.assertIn(LEADER,keys)
        self.assertEqual({k[4] for k in keys},{-i/4 for i in range(18,29)})
        self.assertTrue(all(k[:2]+k[5:]==LEADER[:2]+LEADER[5:] for k in keys))

    def test_grid(self):
        keys = list(grid())
        self.assertEqual(len(set(keys)),275)
        self.assertIn(FIXED,keys)
        self.assertIn(LEADER,keys)
        self.assertTrue(all(k[4]<=-1 for k in keys))

    @unittest.skipIf(sys.version_info < (3,14),'Tick reader requires stdlib zstd')
    def test_last_lower_quote_per_utc_bucket(self):
        from audit_emafib_ticks import reduce_ticks
        rows = b'UTC,AskPrice,BidPrice\n2011-01-01T00:00:10+00:00,1.1,1.2\n2011-01-01T00:04:59+00:00,1.4,1.3\n2011-01-01T00:05:00+00:00,1.6,1.7\n'
        data,stats = reduce_ticks(io.BytesIO(rows))
        self.assertEqual(data.close.tolist(),[1.3,1.6])
        self.assertEqual(data.time.dt.minute.tolist(),[0,5])
        self.assertEqual(stats['inverted'],2)
        with self.assertRaises(ValueError):
            reduce_ticks(io.BytesIO(rows.replace(b'+00:00',b'+01:00')))
