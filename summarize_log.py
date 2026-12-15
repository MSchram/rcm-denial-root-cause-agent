"""
Summarize agent_log.csv into one row per run, then one row per configuration.

Costs are RECALCULATED here from token counts and the price table below,
using each row's own model, so a stale price constant in the agent file
can't distort the summary.

Usage:
    python summarize_log.py                 # reads agent_log.csv
    python summarize_log.py my_log.csv
    python summarize_log.py agent_log.csv 2 # denials per run (default 2)
"""

import csv
import sys
from collections import defaultdict

from pricing import PRICES, cost_usd  # same price table the agent uses

def num(row, key):
    try:
        return int(float(row.get(key) or 0))
    except ValueError:
        return 0

def main(path="agent_log.csv", denials_per_run=2):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    if not rows:
        print("Log is empty.")
        return

    # 1. Roll turns up into runs.
    runs = defaultdict(lambda: {"turns": 0, "in": 0, "out": 0, "cw": 0, "cr": 0,
                                "latency_ms": 0, "model": None, "cache": None,
                                "rarc": "n/a", "lookups": 0})
    for r in rows:
        run = runs[r["run_id"]]
        run["model"] = r["model"]
        run["turns"] += 1
        run["in"] += num(r, "input_tokens")
        run["out"] += num(r, "output_tokens")
        run["cw"] += num(r, "cache_write_tokens")
        run["cr"] += num(r, "cache_read_tokens")
        run["latency_ms"] += num(r, "latency_ms")
        run["lookups"] += sum(1 for t in (r.get("tool_calls") or "").split("; ")
                              if t.startswith("lookup_"))
        if r.get("rarc_tool") not in (None, ""):
            run["rarc"] = "on" if r["rarc_tool"] == "True" else "off"
        if "cache_enabled" in r and r["cache_enabled"] != "":
            run["cache"] = "on" if r["cache_enabled"] == "True" else "off"

    unknown_models = set()
    for run in runs.values():
        if run["cache"] is None:  # older log rows without the cache_enabled column
            run["cache"] = "on?" if (run["cw"] or run["cr"]) else "off?"
        run["cost"] = cost_usd(run["model"], run["in"], run["out"], run["cw"], run["cr"])
        if run["cost"] is None:
            unknown_models.add(run["model"])

    # 2. Per-run detail.
    print(f"{'run_id':<10}{'model':<20}{'cache':<6}{'turns':>6}{'in':>8}"
          f"{'c.write':>9}{'c.read':>8}{'out':>7}{'cost':>11}")
    for rid, run in runs.items():
        cost = f"{run['cost']:.6f}" if run["cost"] is not None else "n/a"
        print(f"{rid:<10}{run['model']:<20}{run['cache']:<6}{run['turns']:>6}{run['in']:>8}"
              f"{run['cw']:>9}{run['cr']:>8}{run['out']:>7}{cost:>11}")

    # 3. Averages per configuration (model + cache), as a Markdown table.
    groups = defaultdict(list)
    for run in runs.values():
        if run["cost"] is not None:
            groups[(run["model"], run["cache"], run["rarc"])].append(run)

    print("\n| Model | Cache | RARC tool | Runs | Avg turns | Avg lookups | Avg in | Avg cache write "
          "| Avg cache read | Avg out | Avg cost / run | Avg cost / denial | Avg latency (s) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for (model, cache, rarc), rs in sorted(groups.items()):
        n = len(rs)
        avg = lambda k: sum(r[k] for r in rs) / n
        print(f"| {model} | {cache} | {rarc} | {n} | {avg('turns'):.1f} | {avg('lookups'):.1f} "
              f"| {avg('in'):.0f} | {avg('cw'):.0f} "
              f"| {avg('cr'):.0f} | {avg('out'):.0f} | ${avg('cost'):.6f} "
              f"| ${avg('cost') / denials_per_run:.6f} | {avg('latency_ms') / 1000:.1f} |")

    if unknown_models:
        print(f"\nNo prices for: {', '.join(sorted(unknown_models))}. Add them to pricing.py.")
    if any(r["cache"].endswith("?") for r in runs.values()):
        print("\n'on?'/'off?' = cache setting guessed from cache tokens "
              "(rows logged before the cache_enabled column existed).")


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "agent_log.csv"
    per_run = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    main(path, per_run)
