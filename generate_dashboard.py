"""Build the offline strategy index from the reviewed catalogue and original logs."""

import argparse
import json
import math
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "strategy_log"
CATALOGUE = LOGS / "research_catalogue.json"
OUTPUT = ROOT / "output/strategy_dashboard.html"
TEMPLATE = ROOT / "utils/strategy_dashboard.html"
STATUSES = ("DEMO", "Validated", "Promising", "On hold", "Incomplete", "Rejected", "Screened out")
METRICS = ("trades", "win_rate", "total_r", "profit_factor", "expectancy", "max_dd_r",
           "max_win_streak", "max_loss_streak", "retention_pct", "years")


def validate(catalogue):
    date.fromisoformat(catalogue["as_of"])
    seen = set()
    for item in catalogue["strategies"]:
        key = item["id"]
        if key in seen or item["status"] not in STATUSES or not item["results"]:
            raise ValueError(f"Duplicate ID, unknown status or missing results: {key}")
        seen.add(key)
        if not all(item.get(k) for k in ("name", "category", "note", "log")):
            raise ValueError(f"Missing overview fields: {key}")
        if (item["status"] == "DEMO") != bool(item.get("demo_name")):
            raise ValueError(f"Check DEMO membership: {key}")
        for row in item["results"]:
            if not row.get("evidence") or not {"symbols", "timeframe", "period"} <= row.keys():
                raise ValueError(f"Incomplete evidence label: {key}")
            for path in filter(None, (item["log"], row["source"], row.get("report"))):
                if (not path.startswith(("strategy_log/", "output/")) or
                        not re.fullmatch(r"[\w./-]+", path) or ".." in path or
                        (path.startswith("strategy_log/") and not (ROOT / path).is_file())):
                    raise ValueError(f"Invalid source for {key}: {path}")
            for field in METRICS:
                value = row.get(field)
                if value is not None and (type(value) not in (float, int) or not math.isfinite(value)):
                    raise ValueError(f"Invalid {field}: {key}")
            if row.get("years", 1) <= 0 or not 0 <= row.get("win_rate", 0) <= 100:
                raise ValueError(f"Check period and win rate: {key}")


def sections(path):
    """Index original text so older decisions remain searchable after a correction."""
    title = path.stem
    heading = ""
    parent = ""
    lines = []
    fenced = False
    for line in path.read_text(encoding="utf-8-sig").splitlines() + ["## End"]:
        if line.startswith("\x60\x60\x60"):
            fenced = not fenced
        if not fenced and line.startswith("# "):
            title = line[2:]
        elif not fenced and line.startswith(("## ", "### ")):
            if any(lines):
                yield title, heading, "\n".join(lines).strip()
            lines = []
            if line.startswith("## "):
                parent = heading = line[3:]
            else:
                heading = parent + " / " + line[4:]
        else:
            lines.append(line)


# Only map unambiguous columns. Never interpret equity DD percentages as R,
# or combine in-sample and out-of-sample fields in one observation.
HEADERS = {
    "trades": ("trades", "test trades", "closes"),
    "win_rate": ("win %", "win rate", "wr", "wr%"),
    "total_r": ("total r", "net r", "r"),
    "profit_factor": ("pf", "net pf"),
    "expectancy": ("exp", "expect", "expectancy", "r/trade", "net expectancy"),
    "max_dd_r": ("max dd r", "closed dd r", "dd r"),
    "max_loss_streak": ("worst loss streak",),
    "retention_pct": ("retention", "retain", "avg retention"),
}


def archived_rows(body):
    headers = []
    for line in body.splitlines():
        if not line.startswith("|") or not line.rstrip().endswith("|"):
            headers = []
            continue
        cells = [v.strip().replace("**", "").replace("\x60", "") for v in line.strip()[1:-1].split("|")]
        if not headers:
            headers = [c.lower() for c in cells]
            continue
        if len(cells) != len(headers) or re.fullmatch(r"[: -]+", cells[0]):
            continue
        data = dict(zip(headers, cells))
        oos = any(h.startswith("oos ") for h in headers)
        metrics = {}
        labels = []
        for h, v in data.items():
            label = h.removeprefix("oos ")
            if label in ("win/loss streak", "w/l streak", "longest w/l") and not oos:
                match = re.fullmatch(r"(\d+)\s*/\s*(\d+)", v)
                if match:
                    metrics["max_win_streak"], metrics["max_loss_streak"] = map(int, match.groups())
                    continue
            key = next((k for k, names in HEADERS.items() if label in names), None)
            if not key or (oos and not h.startswith("oos ") and key != "retention_pct"):
                if v and not h.startswith("is "):
                    labels.append(f"{h} {v}" if h else v)
                continue
            number = v.replace("−", "-").replace(",", "").rstrip("R%")
            if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", number):
                metrics[key] = float(number)
        if len(metrics) >= 2 and ("total_r" in metrics or "expectancy" in metrics):
            yield dict(metrics, variant=" · ".join(labels) or cells[0],
                       evidence="Archive · OOS" if oos else "Archive · log table",
                       symbols=data.get("symbol", data.get("pair", "")),
                       timeframe=data.get("tf", data.get("timeframe", "")),
                       period=data.get("test period", data.get("period", data.get("oos period", ""))))


def build():
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8-sig"))
    validate(catalogue)
    owners = {item["log"]: item["id"] for item in catalogue["strategies"] if item.get("presets")}
    history, archive = [], []
    for path in sorted(LOGS.glob("*.md")):
        source = path.relative_to(ROOT).as_posix()
        owner = owners.get(source)
        if not owner:
            for prefix, key in (("candle_", "candle_confirmation"), ("ema_fib_running_", "ema_fib_running"),
                                ("ema_fib_", "ema_fib_retracement"), ("failed2_", "failed2"),
                                ("ims_reversal_", "ims_reversal"), ("ims_", "ims")):
                if path.stem.startswith(prefix):
                    owner = key
                    break
        for title, heading, body in sections(path):
            index = len(history)
            history.append(dict(name=title, section=heading, body=body, source=source, owner=owner))
            if owner:
                for row in archived_rows(body):
                    archive.append(dict(row, owner=owner, section=heading, source=source, index=index))
    missing = sorted({r[k] for item in catalogue["strategies"] for r in item["results"]
                      for k in ("source", "report") if r.get(k) and not (ROOT / r[k]).is_file()})
    payload = dict(catalogue, statuses=STATUSES, history=history, archive=archive, missing=missing)
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    return TEMPLATE.read_text(encoding="utf-8-sig").replace("<!--CATALOGUE-->", encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the local dashboard needs rebuilding")
    args = parser.parse_args()
    html = build()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != html:
            parser.error("Run python generate_dashboard.py to refresh the dashboard")
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_text(html, encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
