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

import json
import anthropic

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
MODEL = "claude-sonnet-5-5"

# --- 1. Lookup tool: plain Python that YOUR code runs. ------------------------
CARC_CODES = {
    "CO-197": "Precertification/authorization/notification/pre-treatment absent.",
    "CO-16":  "Claim/service lacks information or has submission/billing error(s).",
    "CO-50":  "Non-covered: not deemed a medical necessity by the payer.",
    "CO-29":  "The time limit for filing has expired.",
    "PR-1":   "Deductible amount.",
}

RARC_CODES = {
    "N143": "The patient was not in a hospice program during all or part of the service dates billed.",
    "N150": "Missing/incomplete/invalid model number.",
}

def lookup_carc_code(code: str) -> dict:
    code = code.upper().strip()
    return {"code": code, "description": CARC_CODES.get(code, "Unknown code")}

def lookup_rarc_code(code: str) -> dict:
    code = code.upper().strip()
    return {"code": code, "description": RARC_CODES.get(code, "Unknown code")}

TOOL_FUNCS = {"lookup_carc_code": lookup_carc_code, "lookup_rarc_code": lookup_rarc_code}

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

    for turn in range(max_turns):
        response = client.messages.create(
            model=MODEL,
            max_tokens=2048,
            system=SYSTEM,
            tools=TOOLS,
            messages=messages,
        )
        print(f"\n[turn {turn + 1}] stop_reason={response.stop_reason} "
              f"tokens in/out={response.usage.input_tokens}/{response.usage.output_tokens}")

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
        "Claim 88231 (Aetna, outpatient MRI, $2,140) was denied with CO-197 and remark N143 "
        "and claim 88245 (BCBS, office visit, $180) with CO-29 and no remark. Triage both."
    )

    print("\n=== Triage results ===")
    for r in results:
        print(f"{r['claim_id']}: {r['category']} | "
              f"appealable={r['appealable']} | "
              f"confidence={r['confidence']} | {r['next_action']}")