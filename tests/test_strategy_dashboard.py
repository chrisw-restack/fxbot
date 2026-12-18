import ast
import json
import re
import unittest

import generate_dashboard as dashboard
import live_config


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        html = dashboard.build()
        cls.data = json.loads(html.split('type="application/json">', 1)[1].split("</script>", 1)[0])
        cls.items = cls.data["strategies"]

    def test_demo_matches_local_configuration(self):
        expected = {s.NAME: set(symbols) for s, symbols in live_config.create_live_strategy_specs()}
        actual = {i["demo_name"]: set(i["results"][0]["symbols"].split())
                  for i in self.items if i["status"] == "DEMO"}
        self.assertEqual(actual, expected)

    def test_presets_and_ledger_are_indexed(self):
        tree = ast.parse((dashboard.ROOT / "run_backtest.py").read_text(encoding="utf-8-sig"))
        registry = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                        and getattr(n.targets[0], "id", None) == "STRATEGIES")
        self.assertCountEqual([k.value for k in registry.keys],
                              [p for i in self.items for p in i.get("presets", [])])
        ledger = (dashboard.LOGS / "research_ledger.md").read_text(encoding="utf-8")
        ids = set(re.findall(r"R\d{6}-\d+", ledger))
        self.assertFalse(ids - {i["id"] for i in self.items})

    def test_history_and_source_coverage(self):
        paths = {p.relative_to(dashboard.ROOT).as_posix() for p in dashboard.LOGS.glob("*.md")}
        self.assertEqual(paths, {r["source"] for r in self.data["history"]})
        for r in self.data["archive"]:
            self.assertEqual(r["source"], self.data["history"][r["index"]]["source"])

    def test_oos_does_not_inherit_training_metrics(self):
        body = """| Fold | IS R | OOS R | OOS Exp | OOS WR | Equity DD | Retain |
|---|---|---|---|---|---|---|
| 1 | +88 | −2.1R | -0.021 | 40% | 15% | N/A |"""
        row, = dashboard.archived_rows(body)
        self.assertEqual(row["total_r"], -2.1)
        self.assertEqual(row["win_rate"], 40)
        self.assertNotIn("max_dd_r", row)
        self.assertNotIn("retention_pct", row)

    def test_recorded_metrics_match_local_study_artifacts(self):
        for item in self.items:
            for row in item["results"]:
                path = dashboard.ROOT / row["source"]
                if not path.is_file() or "runs" not in path.parts:
                    continue
                with self.subTest(path=path, evidence=row["evidence"]):
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    if row["evidence"] == "Screen":
                        self.assertNotIn("total_r", row)
                        self.assertFalse(any(f.get("oos") for f in raw.get("folds", [])))
                        continue
                    mode = "cost_stress" if "stress" in row["evidence"] else "primary"
                    metrics = raw.get("oos_metrics") or raw[mode]["metrics"]
                    for field, source in (("trades", "trades"), ("win_rate", "win_rate"),
                                          ("total_r", "total_r"), ("profit_factor", "pf"),
                                          ("max_dd_r", "max_dd_r"), ("expectancy", "expectancy"),
                                          ("max_win_streak", "best_win_streak"),
                                          ("max_loss_streak", "worst_loss_streak")):
                        self.assertAlmostEqual(row.get(field), metrics.get(source), places=5)
