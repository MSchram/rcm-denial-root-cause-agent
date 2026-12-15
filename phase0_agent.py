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

from pricing import cost_usd

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
MODEL = "claude-sonnet-5-5"

# Prompt caching. True = automatic caching: the API caches everything up to the
# last cacheable block and reuses it on the next turn. Set False to compare.
# Prompts under 512 tokens are not cached (no error; cache columns stay 0).
ENABLE_CACHE = True

# --- 0. Telemetry: one CSV row per model call. --------------------------------
LOG_FILE = Path("agent_log.csv")

# Prices live in pricing.py, keyed by model, so every model is costed at its own rates.

LOG_FIELDS = [
    "timestamp_utc", "run_id", "turn", "model", "cache_enabled", "rarc_tool", "stop_reason",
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

    c = cost_usd(MODEL, u.input_tokens, u.output_tokens, cache_write, cache_read)
    cost = round(c, 6) if c is not None else ""  # blank if MODEL isn't in pricing.py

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
            "cache_enabled": ENABLE_CACHE,
            "rarc_tool": any(t["name"] == "lookup_rarc_code" for t in TOOLS),
            "stop_reason": response.stop_reason,
            "input_tokens": u.input_tokens,
            "cache_write_tokens": cache_write,
            "cache_read_tokens": cache_read,
            "output_tokens": u.output_tokens,
            "latency_ms": latency_ms,
            "tool_calls": "; ".join(tool_calls),
            "est_cost_usd": cost,
        })

# --- 1. Lookup tools: plain Python that YOUR code runs. -----------------------
# Switch for the Exercise 6 re-run: True adds lookup_rarc_code.
ENABLE_RARC_TOOL = True

GROUP_CODES = {
    "CO": "Contractual obligation (provider liability; do not bill patient)",
    "PR": "Patient responsibility",
    "OA": "Other adjustment",
    "PI": "Payer-initiated reduction",
}

# Keyed by reason code number, so 'CO-27', 'PR-27', '27' and 'CARC 27' all match.
CARC_CODES = {
    "1":   "Deductible amount.",
    "4":   "The procedure code is inconsistent with the modifier used.",
    "11":  "The diagnosis is inconsistent with the procedure.",
    "16":  "Claim/service lacks information or has submission/billing error(s).",
    "22":  "This care may be covered by another payer per coordination of benefits.",
    "26":  "Expenses incurred prior to coverage.",
    "27":  "Expenses incurred after coverage terminated.",
    "29":  "The time limit for filing has expired.",
    "31":  "Patient cannot be identified as our insured.",
    "45":  "Charge exceeds fee schedule/maximum allowable or contracted/legislated fee arrangement.",
    "50":  "Non-covered: not deemed a medical necessity by the payer.",
    "167": "This (these) diagnosis(es) is (are) not covered.",
    "109": "Claim/service not covered by this payer/contractor. You must send the claim/service to the correct payer/contractor.",
    "197": "Precertification/authorization/notification/pre-treatment absent.",
    "198": "Precertification/notification/authorization/pre-treatment exceeded.",
    "236": "This procedure or procedure/modifier combination is not compatible with another procedure or procedure/modifier combination provided on the same day according to the National Correct Coding Initiative.",
    "252": "An attachment/other documentation is required to adjudicate this claim/service.",
    "288": "Referral absent.",
}

RARC_CODES = {
    "M23":  "Missing invoice.",
    "M76":  "Missing/incomplete/invalid diagnosis or condition.",
    "M127": "Missing patient medical record for this service.",
    "MA04": "Secondary payment cannot be considered without the identity of or payment information from the primary payer.",
    "MA92": "Missing plan information for other insurance.",
    "MA130": "Your claim contains incomplete and/or invalid information, and no appeal rights are afforded because the claim is unprocessable. Submit a new claim with the complete/correct information.",
    "MA61": "Missing/incomplete/invalid social security number or health insurance claim number.",
    "N30":  "Patient ineligible for this service.",
    "N54":  "Claim information is inconsistent with pre-certified/authorized services.",
    "N56":  "Procedure code billed is not correct/valid for the services billed or the date of service billed.",
    "N115": "This decision was based on a Local Coverage Determination (LCD).",
    "N193": "Alert: Specific federal/state/local program may cover this service through another payer.",
    "N210": "Alert: You may appeal this decision.",
    "N382": "Missing/incomplete/invalid patient identifier.",
    "N386": "This decision was based on a National Coverage Determination (NCD).",
    "N351": "Service date outside of the approved treatment plan service dates.",
    "N538": "A facility is responsible for payment to outside providers who furnish these services/supplies/drugs to its patients/residents.",
    "N598": "Alert: Health care policy coverage is primary.",
}

def _clean(code: str) -> str:
    return code.upper().replace("CARC", "").replace("RARC", "").strip(" :")

def _looks_like_rarc(code: str) -> bool:
    return code[:1] in ("M", "N") and code[1:2].isalnum() and code not in GROUP_CODES

def lookup_carc_code(code: str) -> dict:
    c = _clean(code)
    if _looks_like_rarc(c):  # steer the model instead of letting it retry variations
        hint = ("use lookup_rarc_code" if ENABLE_RARC_TOOL
                else "RARC descriptions are provided in the claim context")
        return {"code": code, "error": f"'{code}' is a RARC (remark code), not a CARC; {hint}."}
    group, _, reason = c.replace(" ", "-").rpartition("-")
    reason = reason.lstrip("0") or "0"
    result = {"code": code, "reason_code": reason,
              "description": CARC_CODES.get(reason, "Unknown CARC reason code.")}
    if group in GROUP_CODES:
        result["group_code"] = group
        result["group_meaning"] = GROUP_CODES[group]
    return result

def lookup_rarc_code(code: str) -> dict:
    c = _clean(code)
    return {"code": c, "description": RARC_CODES.get(c, "Unknown RARC code.")}

TOOL_FUNCS = {"lookup_carc_code": lookup_carc_code,
              "lookup_rarc_code": lookup_rarc_code}

# --- 2. Tool schemas: what the model sees. ------------------------------------
LOOKUP_TOOL = {
    "name": "lookup_carc_code",
    "description": (
        "Look up a CARC (Claim Adjustment Reason Code) with its group code, "
        "e.g. 'CO-197' or 'PR-27'. Returns the reason description and the group "
        "code's meaning. Call once per denial; do not retry variations of the "
        "same code. Not for RARC remark codes (e.g. N30, MA04, M127)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Group code + reason, e.g. CO-197"}
        },
        "required": ["code"],
    },
}

RARC_TOOL = {
    "name": "lookup_rarc_code",
    "description": (
        "Look up a RARC (Remittance Advice Remark Code), e.g. 'N30', 'MA04', "
        "'M127'. RARCs add detail to the CARC. Call once per remark code."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "e.g. N30"}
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
                                "authorization", "referral", "coding", "billing_edit",
                                "eligibility",
                                "registration", "coordination_of_benefits",
                                "wrong_payer", "timely_filing",
                                "medical_necessity", "documentation",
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

TOOLS = [LOOKUP_TOOL, RARC_TOOL, TRIAGE_TOOL] if ENABLE_RARC_TOOL else [LOOKUP_TOOL, TRIAGE_TOOL]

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

    print(f"\nTelemetry appended to {LOG_FILE.resolve()}")
