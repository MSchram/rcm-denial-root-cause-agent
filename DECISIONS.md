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
**Observed (cost, 2026-12-12):** Haiku 5.5 was about 13–14× cheaper per run than Sonnet 5.5 ($0.00067 vs. $0.00921 with caching off), even though it produced about 80% more output tokens. Accuracy comparison still pending (Exercise 6). See `results/phase0_summary.md`.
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
**Decision:** Log `cache_write_tokens` and `cache_read_tokens`, and price all four token types with dollar prices copied directly from the pricing table (Sonnet 5.5: $2 input, $10 output, $2.50 cache write, $0.10 cache read per MTok).
**Alternatives:** Multipliers relative to the input price. That was the first version, and it was dropped. The ratios differ by model (Sonnet cache reads are ×0.05, Haiku's ×0.10), and an assumed ratio produced a wrong estimate.
**Takeaway:** Know exactly how each line of the bill is calculated before reporting on it. Store prices in the same form the vendor publishes them, so no conversion step can introduce errors.

### D-009: Turn on prompt caching behind a switch and measure it
**Date:** 2026-12-12
**Context:** Caching lowers cost and latency but doesn't change answer quality. I first assumed the minimum cacheable length was about 1,024 tokens. The docs say it's 512 for Sonnet 5.5 and Haiku 5.5, so the current prompt may already qualify.
**Decision (revised 2026-12-12):** Turn on automatic caching now with an `ENABLE_CACHE` switch, so cached and uncached runs can be compared.
**Plan:** Run the same input with `ENABLE_CACHE` True and False, and compare cost per run and latency in `agent_log.csv`. Re-test in Phase 2, when payer policies and examples grow the stable context.
**Observed:** At first, consecutive identical runs showed no cache hits. The cause was simple: I was running an **older copy of the agent file** that didn't have the caching change. With the correct version, caching took effect: cost per run dropped **34% on Sonnet** ($0.00921 → $0.00610) and **27% on Haiku** ($0.00067 → $0.00049), averaged over 5 runs each. Savings are capped because output tokens (57–71% of cost) are never cached. See `results/phase0_summary.md`.
**Diagnosis steps:** (1) Check the cache write/read columns. (2) Measure prompt size with `client.messages.count_tokens`. (3) Confirm the runs were less than 5 minutes apart and nothing in the prompt or tools changed.
**Takeaway:** Caching pays for richer context, and richer context is what improves accuracy. Optimize when the numbers justify it. When a feature is turned on, verify that it actually takes effect: caching fails silently, so only the telemetry shows whether it's working. And confirm what's actually running before debugging the feature itself. The first "caching bug" was the wrong version of the file, the same lesson as release management in production.

### D-010: Keep raw telemetry out of version control; publish curated results
**Date:** 2026-12-12
**Context:** `agent_log.csv` changes on every run and mixes test runs, failed runs and experiments. It contains nothing sensitive (synthetic data, no keys), but it's noisy and keeps growing.
**Decision:** Keep `*.csv` in `.gitignore`. Publish a curated `results/phase0_summary.md` (model, cache, turns, tokens, cost per run and per denial, plus 2–3 sentences of findings), linked from the README and this log. A cleaned sample can go in `results/` via a `!results/*.csv` exception.
**Alternatives:** Commit the raw log. Rejected, because it adds unrelated changes to every commit and doesn't show a reader anything clear. A `log_turn` call that can be commented out (or an `ENABLE_LOGGING` switch) keeps throwaway runs from cluttering the log.
**Trade-off:** The raw history lives only on my machine, in return for a repo that shows clear evidence instead of raw output.
**Takeaway:** Separate operational data from what you report. Executives and reviewers need the summary and the decision, not the raw log behind them.

### D-011: Check reported figures by recalculating them from the raw data
**Date:** 2026-12-12
**Context:** My first hand-built results table had two rows mislabeled: the cached Sonnet and uncached Haiku rows were swapped. As a result, it implied a 93% caching saving, which is impossible when output tokens make up most of the cost.
**Decision:** Generate result tables with `summarize_log.py`, which recalculates each run's cost from its token counts and the price for that run's model. Log a `cache_enabled` column so configurations can't be confused.
**Alternatives:** Build summaries by hand in Excel. Kept only for quick checks.
**Trade-off:** A small script to maintain, in return for numbers that can be reproduced and defended.
**Takeaway:** Before reporting a number, check that it's physically possible. A 93% saving from caching *input* when most of the cost is *output* should have been an immediate red flag. This is the same principle as data quality checks: test the output against known constraints, not just whether it looks right.

### D-012: Recourse is decided by recent payer-specific outcomes, not model judgment
**Date:** 2026-12-12
**Context:** On CO-29 (timely filing), Haiku consistently recommended reconsideration and Sonnet an appeal if the filing dates lined up. Both are defensible, because the right route is **payer-specific**. In practice, the best route is the one that has recently worked with that payer under similar conditions.
**Decision:**
1. Replace the boolean `appealable` with `appealable` (yes / no / conditional), `recourse` (appeal / reconsideration / corrected_claim / none), `recourse_condition` and `evidence`.
2. Add a `get_recourse_history(payer, denial_code, service_type, lookback_days)` tool that returns recent attempts by recourse type: count, success rate and days to resolution.
3. The agent recommends the route with the strongest recent success and cites the evidence. If there is too little history (threshold to be set, e.g. fewer than 5 similar attempts), it returns `conditional` and routes the case to a person.
4. Eval answers are taken from the outcome history, not from model output.
5. Phase 1 adds synthetic recourse-outcome history with payer patterns set on purpose (e.g. BCBS favors reconsideration for CO-29), so evals can test whether the agent follows the evidence.
**Alternatives:** (a) Keep the boolean and tune the prompt until the models agree. Rejected, because it forces agreement on an answer the schema can't express. (b) Let the model choose a route from general knowledge. Rejected, because the right route is payer-specific and changes over time.
**Trade-off:** More data to build and maintain (outcome history), in return for recommendations that are based on evidence, can be explained and adapt as payer behavior changes.
**Takeaway:** When two capable models disagree, check whether the question can be answered from what they know. Here it couldn't: the answer depends on recent operational data. The agent's job is to retrieve and apply that evidence, not to guess. This approach is what turns a language model into decision support.

### D-013: Treat output length as the main driver of latency and cost; report variability
**Date:** 2026-12-12
**Context:** Haiku was faster on lookup turns (short output) but slower on `record_triage` (long output), and it wrote about 80% more output overall. One uncached Haiku run had a spike in both output and latency on `record_triage`.
**Decision:** (1) Tighten the output: one-sentence rationale, concise `next_action`, a lower `max_tokens`. (2) Report median and maximum alongside averages. (3) Log the `record_triage` content so outliers can be examined.
**Observed:** *(fill in after tightening the output: change in output tokens, latency and cost per model)*
**Takeaway:** For agents, output tokens are the main lever on cost and latency, and averages hide outliers. The same principle applies to SLAs: an average that looks fine can hide the slow cases a person actually waits on.

---

## Open questions
- What confidence threshold, if any, would justify skipping human review for a category? *(Needs Phase 4 evals.)*
- For recourse history: what lookback window and minimum sample size count as "recent, similar" evidence? How similar is similar enough (same payer + code + service type, or also plan or region)?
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
