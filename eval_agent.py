"""
Exercise 6 - Evaluate the denial agent against labeled scenarios in Excel.

Each row of the worksheet becomes one agent run. The agent's `category` is
compared with your `expected_category`, and results are written to a new
workbook. Token and cost telemetry still goes to agent_log.csv as usual.

Setup (one time):
    pip install openpyxl

Usage:
    python eval_agent.py eval_cases.xlsx                       # default model in phase0_agent.py
    python eval_agent.py eval_cases.xlsx claude-haiku-5-5      # one model
    python eval_agent.py eval_cases.xlsx claude-sonnet-5-5 claude-haiku-5-5   # compare
    Add --no-cache and/or --no-rarc to switch off prompt caching or the RARC tool:
    python eval_agent.py eval_cases.xlsx claude-sonnet-5-5 claude-haiku-5-5 --no-cache

Required columns (row 1 headers, any order, case-insensitive):
    case_id, claim_id, payer, service, amount, denial_code, expected_category
Optional column:
    context    - extra facts for the agent (remark codes, dates, notes)
"""

import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook

import phase0_agent as agent

EVAL_AGENT_VERSION = "2026-12-14b"  # printed at start, to confirm which copy is running

REQUIRED = ["case_id", "claim_id", "payer", "service", "amount",
            "denial_code", "expected_category"]
VALID_CATEGORIES = set(
    agent.TRIAGE_TOOL["input_schema"]["properties"]["results"]["items"]
    ["properties"]["category"]["enum"]
)


def load_cases(path: str) -> list[dict]:
    ws = load_workbook(path, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    headers = [str(h).strip().lower() if h is not None else "" for h in rows[0]]

    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        sys.exit(f"Missing column(s) in {path}: {', '.join(missing)}")

    cases = []
    for i, row in enumerate(rows[1:], start=2):
        case = {h: v for h, v in zip(headers, row) if h}
        if all(v in (None, "") for v in case.values()):
            continue  # skip blank rows
        expected = str(case.get("expected_category") or "").strip().lower()
        if expected not in VALID_CATEGORIES:
            sys.exit(f"Row {i}: expected_category '{expected}' must be one of "
                     f"{sorted(VALID_CATEGORIES)}")
        case["expected_category"] = expected
        cases.append(case)
    return cases


def build_prompt(case: dict) -> str:
    amount = case.get("amount")
    amount_txt = f"${float(amount):,.2f}" if isinstance(amount, (int, float)) else str(amount)
    prompt = (f"Claim {case['claim_id']} ({case['payer']}, {case['service']}, {amount_txt}) "
              f"was denied with {case['denial_code']}.")
    if case.get("context"):
        prompt += f" Additional context: {str(case['context']).strip().rstrip('.')}."
    return prompt + " Triage it."


def run_eval(cases: list[dict], model: str) -> list[dict]:
    agent.MODEL = model  # run_agent and the logger both read this at call time
    results = []
    for case in cases:
        print(f"\n=== {model} | case {case['case_id']} ===")
        row = {"model": model, "case_id": case["case_id"],
               "denial_code": case["denial_code"],
               "expected": case["expected_category"]}
        try:
            out = agent.run_agent(build_prompt(case))[0]
            row.update(predicted=out.get("category"),
                       appealable=out.get("appealable"),
                       confidence=out.get("confidence"),
                       next_action=out.get("next_action"),
                       rationale=out.get("rationale"),
                       error="")
        except Exception as e:  # keep going; a failed case counts as wrong
            row.update(predicted="", appealable="", confidence="",
                       next_action="", rationale="", error=str(e))
        row["correct"] = row["predicted"] == row["expected"]
        results.append(row)
    return results


def report(results: list[dict], model: str) -> None:
    n = len(results)
    correct = sum(r["correct"] for r in results)
    errors = sum(1 for r in results if r["error"])
    print(f"\n##### {model}: {correct}/{n} correct ({correct / n:.0%})"
          f"{f', {errors} error(s)' if errors else ''}")

    # Where it went wrong: expected -> predicted
    misses = Counter((r["expected"], r["predicted"] or "ERROR")
                     for r in results if not r["correct"])
    for (exp, pred), k in misses.most_common():
        print(f"   {exp:<24} -> {pred:<24} x{k}")

    # Is confidence meaningful? Compare average confidence on right vs. wrong.
    def avg_conf(rows):
        vals = [r["confidence"] for r in rows if isinstance(r["confidence"], (int, float))]
        return f"{sum(vals) / len(vals):.2f}" if vals else "n/a"
    print(f"   avg confidence when right: {avg_conf([r for r in results if r['correct']])}"
          f" | when wrong: {avg_conf([r for r in results if not r['correct']])}")


def save(all_results: list[dict]) -> Path:
    out = Path(f"eval_results_{datetime.now():%Y%m%d_%H%M}.xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = "results"
    cols = ["model", "case_id", "denial_code", "expected", "predicted", "correct",
            "appealable", "confidence", "next_action", "rationale", "error"]
    ws.append(cols)
    for r in all_results:
        ws.append([r[c] for c in cols])

    summary = wb.create_sheet("summary")
    summary.append(["model", "cases", "correct", "accuracy"])
    for model in dict.fromkeys(r["model"] for r in all_results):
        rows = [r for r in all_results if r["model"] == model]
        k = sum(r["correct"] for r in rows)
        summary.append([model, len(rows), k, round(k / len(rows), 3)])
    wb.save(out)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--no-cache" in flags:
        agent.ENABLE_CACHE = False
    if "--no-rarc" in flags:
        agent.TOOLS = [t for t in agent.TOOLS if t["name"] != "lookup_rarc_code"]
        agent.ENABLE_RARC_TOOL = False
    unknown_flags = flags - {"--no-cache", "--no-rarc"}
    if unknown_flags:
        sys.exit(f"Unknown option(s): {', '.join(sorted(unknown_flags))}. "
                 "Valid options: --no-cache, --no-rarc")
    cases = load_cases(args[0])
    models = args[1:] or [agent.MODEL]
    # Fail fast, before any API calls, if a model name is wrong or has no price.
    from pricing import PRICES
    bad = [m for m in models if m not in PRICES]
    if bad:
        sys.exit(f"Unknown model(s): {', '.join(bad)}. Expected one of: "
                 f"{', '.join(PRICES)}. (If '--' options show up here, "
                 "this eval_agent.py is an older copy.)")
    rarc_on = any(t["name"] == "lookup_rarc_code" for t in agent.TOOLS)
    print(f"eval_agent.py version {EVAL_AGENT_VERSION}")
    print(f"Loaded {len(cases)} cases; models: {', '.join(models)}; "
          f"cache={'on' if agent.ENABLE_CACHE else 'off'}; rarc_tool={'on' if rarc_on else 'off'}")

    all_results = []
    for model in models:
        results = run_eval(cases, model)
        report(results, model)
        all_results += results

    print(f"\nResults saved to {save(all_results).resolve()}")
    print("Cost and tokens: python summarize_log.py agent_log.csv 1")
