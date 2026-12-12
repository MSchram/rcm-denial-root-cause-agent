"""
Phase 0 - Denial Desk: agent loop with structured output via a tool schema.

The model looks up denial codes with lookup_carc_code, then "submits" its
final answer by calling record_triage. The API returns that answer as a
Python dict (block.input), so no text parsing or json.loads is needed.

Setup:
    pip install anthropic
    PowerShell:  $env:ANTHROPIC_API_KEY="sk-ant-..."
    Mac/Linux:   export ANTHROPIC_API_KEY="sk-ant-..."
    python phase0_agent.py
"""

import csv
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import anthropic

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
MODEL = "claude-haiku-5-5"

LOG_ENABLED = False  # set False to disable telemetry logging

# Prompt caching. True = automatic caching: the API caches everything up to the
# last cacheable block and reuses it on the next turn. Set False to compare.
# Prompts under 512 tokens are not cached (no error; cache columns stay 0).
ENABLE_CACHE = True

# --- 0. Telemetry: one CSV row per model call. --------------------------------
LOG_FILE = Path("agent_log.csv")

# Fill these in from the pricing page (USD per 1 million tokens) to get a cost
# column. Left as None, the cost column stays blank instead of showing a wrong number.
# USD per 1 million tokens for claude-sonnet-5-5, copied from the pricing page
# (2026-12-12). When you change MODEL, copy that model's row into all four.
if MODEL == "claude-sonnet-5-5":
    PRICE_PER_MTOK_IN          = 2.00    # "Input"
    PRICE_PER_MTOK_OUT         = 10.00   # "Output"
    PRICE_PER_MTOK_CACHE_WRITE = 2.50    # "5m writes"
    PRICE_PER_MTOK_CACHE_READ  = 0.10    # "Hits and refreshes"

if MODEL == "claude-haiku-5-5":
    PRICE_PER_MTOK_IN          = 0.10
    PRICE_PER_MTOK_OUT         = 0.50
    PRICE_PER_MTOK_CACHE_WRITE = 0.125
    PRICE_PER_MTOK_CACHE_READ  = 0.01

LOG_FIELDS = [
    "timestamp_utc", "run_id", "turn", "model", "stop_reason",
    "input_tokens", "cache_write_tokens", "cache_read_tokens", "output_tokens",
    "latency_ms", "tool_calls", "est_cost_usd",
]

def log_turn(run_id: str, turn: int, response, latency_ms: int) -> None:
    tool_calls = [
        f"{b.name}({json.dumps(b.input)})" if b.name != "record_triage" else b.name
        for b in response.content if b.type == "tool_use"
    ]
    u = response.usage
    # input_tokens does NOT include cached tokens; they are reported separately.
    cache_write = getattr(u, "cache_creation_input_tokens", 0) or 0
    cache_read = getattr(u, "cache_read_input_tokens", 0) or 0

    cost = ""
    prices = (PRICE_PER_MTOK_IN, PRICE_PER_MTOK_OUT,
              PRICE_PER_MTOK_CACHE_WRITE, PRICE_PER_MTOK_CACHE_READ)
    if all(p is not None for p in prices):
        cost = round((
            u.input_tokens * PRICE_PER_MTOK_IN
            + cache_write * PRICE_PER_MTOK_CACHE_WRITE
            + cache_read * PRICE_PER_MTOK_CACHE_READ
            + u.output_tokens * PRICE_PER_MTOK_OUT
        ) / 1e6, 6)

    is_new = not LOG_FILE.exists()
    with LOG_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerow({
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": run_id,
            "turn": turn,
            "model": MODEL,
            "stop_reason": response.stop_reason,
            "input_tokens": u.input_tokens,
            "cache_write_tokens": cache_write,
            "cache_read_tokens": cache_read,
            "output_tokens": u.output_tokens,
            "latency_ms": latency_ms,
            "tool_calls": "; ".join(tool_calls),
            "est_cost_usd": cost,
        })

# --- 1. Lookup tool: plain Python that YOUR code runs. ------------------------
CARC_CODES = {
    "CO-197": "Precertification/authorization/notification/pre-treatment absent.",
    "CO-16":  "Claim/service lacks information or has submission/billing error(s).",
    "CO-50":  "Non-covered: not deemed a medical necessity by the payer.",
    "CO-29":  "The time limit for filing has expired.",
    "PR-1":   "Deductible amount.",
}

def lookup_carc_code(code: str) -> dict:
    code = code.upper().strip()
    return {"code": code, "description": CARC_CODES.get(code, "Unknown code")}

TOOL_FUNCS = {"lookup_carc_code": lookup_carc_code}

# --- 2. Tool schemas: what the model sees. ------------------------------------
LOOKUP_TOOL = {
    "name": "lookup_carc_code",
    "description": (
        "Look up the official description of a CARC denial code "
        "(group code + reason, e.g. 'CO-197'). Use this for every denial code "
        "before deciding its category."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "e.g. CO-197"}
        },
        "required": ["code"],
    },
}

# Output tool: never executed. Its schema defines the final answer's shape.
TRIAGE_TOOL = {
    "name": "record_triage",
    "description": (
        "Record the final triage result for every denial. Call this exactly "
        "once, after all denial codes have been looked up."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim_id":    {"type": "string"},
                        "denial_code": {"type": "string"},
                        "category": {
                            "type": "string",
                            "enum": [
                                "authorization", "coding", "eligibility",
                                "timely_filing", "medical_necessity",
                                "patient_responsibility",
                            ],
                        },
                        "appealable":  {"type": "boolean"},
                        "confidence":  {"type": "number",
                                        "description": "0 to 1"},
                        "next_action": {"type": "string"},
                        "rationale":   {"type": "string",
                                        "description": "One sentence"},
                    },
                    "required": [
                        "claim_id", "denial_code", "category", "appealable",
                        "confidence", "next_action", "rationale",
                    ],
                },
            }
        },
        "required": ["results"],
    },
}

TOOLS = [LOOKUP_TOOL, TRIAGE_TOOL]

SYSTEM = (
    "You are a revenue cycle denial analyst. For each denial, look up the "
    "denial code, then determine the root-cause category, whether it is "
    "appealable, your confidence, and the single best next action. "
    "When finished, call record_triage with the results for all denials."
)

def normalize_results(results) -> list[dict]:
    """Models occasionally send a nested array as a JSON *string* instead of
    a real list. Convert it so the rest of the code always gets list[dict]."""
    if isinstance(results, str):
        results = json.loads(results)
    if isinstance(results, dict):          # a single result, not wrapped in a list
        results = [results]
    if not isinstance(results, list) or not all(isinstance(r, dict) for r in results):
        raise ValueError(f"Unexpected record_triage shape: {results!r}")
    return results

# --- 3. The agent loop. -------------------------------------------------------
def run_agent(user_input: str, max_turns: int = 6) -> list[dict]:
    messages = [{"role": "user", "content": user_input}]
    run_id = uuid.uuid4().hex[:8]  # groups all turns of one run in the log

    for turn in range(max_turns):
        request = dict(
            model=MODEL,
            max_tokens=2048,
            system=SYSTEM,
            tools=TOOLS,
            messages=messages,
        )
        if ENABLE_CACHE:
            request["cache_control"] = {"type": "ephemeral"}  # 5-minute cache

        start = time.perf_counter()
        response = client.messages.create(**request)
        latency_ms = int((time.perf_counter() - start) * 1000)

        if LOG_ENABLED:
            log_turn(run_id, turn + 1, response, latency_ms)

        u = response.usage
        print(f"\n[turn {turn + 1}] stop_reason={response.stop_reason} "
              f"tokens in/out={u.input_tokens}/{u.output_tokens} "
              f"cache write/read={getattr(u, 'cache_creation_input_tokens', 0) or 0}"
              f"/{getattr(u, 'cache_read_input_tokens', 0) or 0}")

        # Final answer? If the model called record_triage, we're done.
        for block in response.content:
            if block.type == "tool_use" and block.name == "record_triage":
                print("  -> record_triage received (final answer)")
                return normalize_results(block.input.get("results"))

        if response.stop_reason != "tool_use":
            raise RuntimeError("Model finished without calling record_triage.")

        # Otherwise, run the lookup tools it asked for and send results back.
        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                print(f"  -> tool call: {block.name}({json.dumps(block.input)})")
                result = TOOL_FUNCS[block.name](**block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result),
                })
        messages.append({"role": "user", "content": tool_results})

    raise RuntimeError("Stopped: hit max_turns without a final answer.")


if __name__ == "__main__":
    results = run_agent(
        "Claim 88231 (Aetna, outpatient MRI, $2,140) was denied with CO-197 "
        "and claim 88245 (BCBS, office visit, $180) with CO-29. Triage both."
    )

    print("\n=== Triage results ===")
    for r in results:
        print(f"{r['claim_id']}: {r['category']} | "
              f"appealable={r['appealable']} | "
              f"confidence={r['confidence']} | {r['next_action']}")

if LOG_ENABLED:
    print(f"\nTelemetry appended to {LOG_FILE.resolve()}")