# Decision Log: Denial Desk

A running record of design decisions, the trade-offs behind them, and what I'd tell a team or an executive about each one. Newest entries go at the bottom of each phase.

**Format:** each decision lists its context, the decision, the alternatives considered, the trade-offs and the leadership takeaway. *Fill in "Observed" with what actually happened when you ran it.*

---

## Project-level decisions

### D-001: Synthetic data only, no PHI
**Date:** 2026-11-30
**Context:** The agent processes claims and denials, which in real life contain PHI.
**Decision:** Use only synthetic or public data (Synthea, CMS synthetic files, public CARC/RARC code lists, invented payer rules).
**Alternatives:** De-identified real data. Rejected, because the compliance burden isn't justified for a learning project.
**Trade-off:** Synthetic data is cleaner than real remits, so accuracy results will be optimistic.
**Takeaway:** Governance comes first, not last. Any production version would need a BAA with the model provider, PHI handling controls and an audit trail before it touched real data.

### D-002: The agent recommends and a person decides
**Date:** 2026-11-30
**Context:** Appeals and write-offs have financial and compliance consequences.
**Decision:** The agent never submits, writes off or sends anything. Every action needs a person's approval.
**Alternatives:** Auto-act above a confidence threshold. Deferred until evals show the confidence scores can be trusted.
**Trade-off:** Less automation now, in return for safety and trust.
**Takeaway:** Earn autonomy with evidence. The threshold for automatic action should be set from eval data, not chosen in advance.

### D-003: Python for the agent, C#/.NET for the MCP server
**Date:** 2026-11-30
**Context:** I have deep .NET experience, but most agent examples and tutorials are in Python.
**Decision:** Learn agent fundamentals in Python, then build the Phase 3 MCP server in C#.
**Trade-off:** Two languages in one repo, in return for a faster learning curve now and using my strongest skills later.
**Takeaway:** Pick tools to match each phase's goal (speed of learning vs. long-term maintainability), rather than standardizing too early.

### D-004: Start with a mid-tier model (Sonnet)
**Date:** 2026-11-30
**Context:** Model choice drives both quality and cost.
**Decision:** Use `claude-sonnet-5-5` as the default, and compare it with a smaller model (Haiku) in Phase 0, Exercise 5.
**Observed:** *(fill in after Exercise 5: accuracy and cost for each model)*
**Takeaway:** Model selection is a unit-economics decision. Use the cheapest model that meets the accuracy bar for each task.

---

## Phase 0: Fundamentals

### D-005: Structured output via a tool schema instead of prompt-only JSON
**Date:** 2026-12-11
**Context:** Downstream use (BI, worklists, evals) needs predictable fields. Asking for JSON in the prompt works most of the time, but the output sometimes comes wrapped in code fences or extra text.
**Decision:** Define a `record_triage` tool whose schema is the output contract. The model "submits" its answer by calling it, and the API returns the answer as structured data.
**Alternatives:** Prompt-only JSON plus `json.loads` with fence-stripping. That was the first version, kept as a learning step.
**Trade-off:** Somewhat more setup, in return for enforced structure and an `enum` that limits `category` to six allowed values.
**Takeaway:** Treat agent output like an API contract. Free text is fine for people to read; systems need a schema.

### D-006: Validate the agent's output where it enters my code
**Date:** 2026-12-11
**Context:** Even with a schema, the model sometimes returned the `results` array as a JSON *string* instead of a list. That caused `string indices must be integers, not 'str'`.
**Decision:** Add `normalize_results()` to convert JSON text, a single object or a list into a list of dictionaries, and raise a clear error for anything else.
**Trade-off:** A few lines of defensive code, in return for no silent failures.
**Takeaway:** A schema reduces variance but doesn't remove it. Validate at every interface, which is the same principle as data quality checks in a pipeline.

### D-007: Log telemetry for every model call from day one
**Date:** 2026-12-11
**Context:** Cost and performance can't be managed without measurement. Agent loops make several model calls per task.
**Decision:** Append one row per model call to `agent_log.csv`: run ID, turn, stop reason, token counts, latency, tool calls and estimated cost. Prices are left blank until confirmed, so the log never shows a made-up number.
**Observed:** *(fill in: tokens and turns per run; note that input tokens grow each turn because the full history is resent)*
**Takeaway:** Build observability in from the start. Cost per denial is the metric that decides whether this would replace or support FTE effort.

### D-008: Make the cost estimate account for prompt caching
**Date:** 2026-12-12
**Context:** With prompt caching, the API reports cache writes and cache reads separately from `input_tokens`, and bills them at different rates. The first cost formula ignored them.
**Decision:** Log `cache_write_tokens` and `cache_read_tokens`, and price them with configurable multipliers (×1.25 for writes, ×0.10 for reads; confirm on the pricing page).
**Takeaway:** Know exactly how each line of the bill is calculated before reporting on it. A cost model that misses a line item hides real spend.

### D-009: Defer prompt caching until the stable prompt is large enough
**Date:** 2026-12-12
**Context:** Caching lowers cost and latency but doesn't change answer quality. The current system prompt plus tools is probably below the minimum cacheable length.
**Decision:** Don't turn on caching yet. Revisit it in Phase 2, when the payer policies, code references and worked examples make the stable context large.
**Plan:** Measure cost per denial and latency before and after.
**Takeaway:** Caching pays for richer context, and richer context is what improves accuracy. Optimize when the numbers justify it.

---

## Open questions
- What confidence threshold, if any, would justify skipping human review for a category? *(Needs Phase 4 evals.)*
- Which denial category should be the first to go end to end in Phase 2? *(Leaning toward authorization.)*
- DuckDB or Snowflake for Phase 1? *(Snowflake would add Openflow experience; DuckDB is faster to set up.)*

---

## Template

```
### D-0XX: <title>
**Date:**
**Context:**
**Decision:**
**Alternatives:**
**Trade-off:**
**Observed:**
**Takeaway:**
```
