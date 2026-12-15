"""
Single source of truth for model prices (USD per 1 million tokens).

Copied from Anthropic's pricing page on 2026-12-12. Haiku prices are for
prompts up to 100,000 tokens. Both phase0_agent.py (live log) and
summarize_log.py (recalculation) read from here, so they can't disagree.
"""

PRICES = {
    "claude-sonnet-5-5": {"in": 2.00, "out": 10.00, "cache_write": 2.50,  "cache_read": 0.10},
    "claude-haiku-5-5":  {"in": 0.10, "out": 0.50,  "cache_write": 0.125, "cache_read": 0.01},
}


def cost_usd(model: str, input_tokens: int, output_tokens: int,
             cache_write_tokens: int = 0, cache_read_tokens: int = 0):
    """Return the cost in USD, or None if the model has no price entry."""
    p = PRICES.get(model)
    if p is None:
        return None
    return (input_tokens * p["in"]
            + output_tokens * p["out"]
            + cache_write_tokens * p["cache_write"]
            + cache_read_tokens * p["cache_read"]) / 1e6
