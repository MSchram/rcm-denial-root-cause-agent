"""
Phase 0 - Denial Desk: your first agent loop.

Setup:
    pip install anthropic
    export ANTHROPIC_API_KEY="sk-ant-..."     # Windows: setx ANTHROPIC_API_KEY "sk-ant-..."
    python phase0_agent.py
"""

import json
import anthropic

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
MODEL = "claude-sonnet-5-5"

# --- 1. The "tool": plain Python. The model never runs this; YOU do. ---------
CARC_CODES = {
    "CO-197": "Precertification/authorization/notification/pre-treatment absent.",
    "CO-16":  "Claim/service lacks information or has submission/billing error(s).",
    "CO-50":  "Non-covered: not deemed a medical necessity by the payer.",
    "CO-29":  "The time limit for filing has expired.",
    "PR-1":   "Deductible amount.",
}

RARC_CODES = {
    "N143": "The patient was not in a hospice program during all or part of the service dates billed.",
    "N153": "Missing/incomplete/invalid room and board rate.",    
}

def lookup_carc_code(code: str) -> dict:
    code = code.upper().strip()
    return {"code": code, "description": CARC_CODES.get(code, "Unknown code")}

def lookup_remark_code(code: str) -> dict:
    code = code.upper().strip()
    return {"code": code, "description": RARC_CODES.get(code, "Unknown code")}

# --- 2. The tool's "contract": what the model sees. ---------------------------
TOOLS = [
    {
        "name": "lookup_carc_code",
        "description": (
            "Look up the official description of a CARC denial code "
            "(group code + reason, e.g. 'CO-197'). Use this whenever a denial "
            "code needs to be interpreted."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "e.g. CO-197"}
            },
            "required": ["code"],
        },
    },
    {
        "name": "lookup_remark_code",
        "description": (
            "Look up the official description of a remark denial code "
            "(e.g. 'N143'). Use this whenever a denial "
            "remark code needs to be interpreted."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "e.g. N143"}
            },
            "required": ["code"],
        },
    },
]

TOOL_FUNCS = {"lookup_carc_code": lookup_carc_code, "lookup_remark_code": lookup_remark_code}

SYSTEM = """You are a revenue cycle denial analyst.
For each denial, determine the root cause and next action.

Respond with ONLY a JSON array, no other text, in this exact format:
[
  {
    "claim_id": "string",
    "denial_code": "string",
    "remark_code": "string",
    "category": "authorization | coding | eligibility | timely_filing | medical_necessity | patient_responsibility",
    "appealable": true or false,
    "confidence": number between 0 and 1,
    "next_action": "string",
    "rationale": "one sentence"
  }
]"""

# --- 3. The agent loop. -------------------------------------------------------
def run_agent(user_input: str, max_turns: int = 5) -> str:
    messages = [{"role": "user", "content": user_input}]

    for turn in range(max_turns):
        response = client.messages.create(
            model=MODEL,
            max_tokens=1024,
            system=SYSTEM,
            tools=TOOLS,
            messages=messages,
        )
        print(f"\n[turn {turn + 1}] stop_reason={response.stop_reason} "
              f"tokens in/out={response.usage.input_tokens}/{response.usage.output_tokens}")

        # Keep the assistant's reply in the conversation history.
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            return "".join(b.text for b in response.content if b.type == "text")

        # Run every tool the model asked for, then hand results back.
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

    return "Stopped: hit max_turns."

def parse_json(text: str):
    # Models sometimes wrap JSON in ```json ... ``` fences. Strip them.
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1]      # drop the opening ```json line
        cleaned = cleaned.rsplit("```", 1)[0]    # drop the closing ```
    return json.loads(cleaned)

if __name__ == "__main__":
    answer = run_agent(
        "Claim 88231 (Aetna, outpatient MRI, $2,140) was denied with CO-197 N143"
        "and claim 88245 (BCBS, office visit, $180) with CO-29 with no remark. Triage both."
    )

    try:
        results = parse_json(answer)
    except json.JSONDecodeError as e:
        print("Could not parse JSON:", e)
        print("Raw answer was:\n", answer)
    else:
        for r in results:
            print(f"{r['claim_id']}: {r['category']} | "
                  f"appealable={r['appealable']} | "
                  f"confidence={r['confidence']} | {r['next_action']}")