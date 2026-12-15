# Decision Log: Denial Desk

A running record of design decisions, the trade-offs behind them, and what I'd tell a team or an executive about each one. Newest entries go at the bottom of each phase.

**Format:** each decision lists its context, the decision, the alternatives considered, the trade-offs and the leadership takeaway.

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
**Observed (cost, 2026-12-12):** Haiku 5.5 was about 13–14× cheaper per run than Sonnet 5.5 ($0.00067 vs. $0.00921 with caching off), even though it produced about 80% more output tokens. See `results/phase0_summary.md`. **Accuracy (2026-12-15):** equal: 10/10 each on the original set and 22–23/24 each on the hard set. Haiku's guidance was preferred in 5 of 6 cases where the models differed. Decision recorded in D-017.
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
**Observed:** Denials were always triaged in two turns, and cost was minimal compared with FTE costs for a preliminary evaluation.
**Takeaway:** Build observability in from the start. Cost per denial is the metric that decides whether this would replace or support FTE effort.

### D-008: Make the cost estimate account for prompt caching
**Date:** 2026-12-12
**Context:** With prompt caching, the API reports cache writes and cache reads separately from `input_tokens`, and bills them at different rates. The first cost formula was written before caching was turned on, so it ignored them. Once caching was enabled, cache tokens appeared in the usage data and had to be priced.
**Decision:** Log `cache_write_tokens` and `cache_read_tokens`, and price all four token types with dollar prices copied directly from the pricing table (Sonnet 5.5: $2 input, $10 output, $2.50 cache write, $0.10 cache read per MTok).
**Takeaway:** Know exactly how each line of the bill is calculated before reporting on it. Store prices in the same form the vendor publishes them, so no conversion step can introduce errors.

### D-009: Turn on prompt caching behind a switch and measure it
**Date:** 2026-12-12
**Context:** Caching lowers cost and latency but doesn't change answer quality. I first assumed the minimum cacheable length was about 1,024 tokens. The docs say it's 512 for Sonnet 5.5 and Haiku 5.5, so the current prompt may already qualify.
**Decision (revised 2026-12-12):** Turn on automatic caching now with an `ENABLE_CACHE` switch, so cached and uncached runs can be compared.
**Plan:** Run the same input with `ENABLE_CACHE` True and False, and compare cost per run and latency in `agent_log.csv`. Re-test in Phase 2, when payer policies and examples grow the stable context.
**Observed:** At first, consecutive identical runs showed no cache hits. The cause was simple: I was running an **older copy of the agent file** that didn't have the caching change. With the correct version, caching took effect: cost per run dropped **34% on Sonnet** ($0.00921 → $0.00610) and **27% on Haiku** ($0.00067 → $0.00049), averaged over 5 runs each. Savings are capped because output tokens (57–71% of cost) are never cached. See `results/phase0_summary.md`.
**Diagnosis steps:** (1) Check the cache write/read columns. (2) Measure prompt size with `client.messages.count_tokens`. (3) Confirm the runs were less than 5 minutes apart and nothing in the prompt or tools changed.
**Takeaway:** Caching doesn't change the agent's answers; it lowers the cost of repeated context. Those savings help fund agent enhancements, such as richer context (payer policies, code tables, worked examples) or additional lookups, without raising cost per denial. For example, they could pay for a lookup of the probability of appeal success from recent payer-specific outcomes (D-012). When a feature is turned on, verify that it actually takes effect: caching fails silently, so only the telemetry shows whether it's working. And confirm what's actually running before debugging the feature itself. The first "caching bug" was the wrong version of the file, the same lesson as release management in production.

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
**Status:** Decided; implementation planned for Phases 1–2. Phase 0 keeps the original schema (boolean `appealable`, free-text `next_action` and `rationale`), and recourse guidance currently appears only in that free text.
**Context:** On CO-29 (timely filing), Haiku consistently recommended reconsideration and Sonnet an appeal if the filing dates lined up. Both are defensible, because the right route is **payer-specific**. In practice, the best route is the one that has recently worked with that payer under similar conditions.
**Decision:**
1. Replace the boolean `appealable` with `appealable` (yes / no / conditional), `recourse` (appeal / reconsideration / corrected_claim / write_off), `recourse_condition` and `evidence`.
2. Add a `get_recourse_history(payer, denial_code, service_type, lookback_days)` tool that returns recent attempts by recourse type: count, success rate and days to resolution.
3. The agent recommends the route with the strongest recent success and cites the evidence. Where the payer requires a specific first step (e.g. reconsideration before appeal), that requirement comes first; where it doesn't, success history decides how the case is framed and routed. If there is too little history (threshold to be set, e.g. fewer than 5 similar attempts), it returns `conditional` and routes the case to a person.
4. Success history can also point to **write-off**. If a route almost never succeeds with a given payer for similar denials, pursuing it costs rep time with little expected recovery. The comparison is expected recovery (success rate × amount) against the cost of working the case.
5. Eval answers are taken from the outcome history, not from model output.
6. Phase 1 adds synthetic recourse-outcome history with payer patterns set on purpose (e.g. BCBS favors reconsideration for CO-29), so evals can test whether the agent follows the evidence.
**Alternatives:** (a) Keep the boolean and tune the prompt until the models agree. Rejected, because it forces agreement on an answer the schema can't express. (b) Let the model choose a route from general knowledge. Rejected, because the right route is payer-specific and changes over time.
**Trade-off:** More data to build and maintain (outcome history), in return for recommendations that are based on evidence, can be explained and adapt as payer behavior changes.
**Takeaway:** When two capable models disagree, check whether the question can be answered from what they know. Here it couldn't: the answer depends on recent operational data. The agent's job is to retrieve and apply that evidence, not to guess. This approach is what turns a language model into decision support.

### D-013: Output length: keep the fuller rationale; report variability
**Date:** 2026-12-12 (revised 2026-12-15)
**Context:** Haiku was faster on lookup turns (short output) but slower on `record_triage` (long output), and it wrote about 80% more output overall. One uncached Haiku run had a spike in both output and latency on `record_triage`.
**Original decision:** Tighten the output (one-sentence rationale, concise `next_action`, lower `max_tokens`) to cut cost and latency.
**Revised decision (2026-12-15):** Keep the fuller rationale and next-action guidance. Continue to (1) report median and maximum alongside averages and (2) save the full `record_triage` output so outliers can be examined (done in D-019).
**Observed:** The hard-case runs showed the value of the longer output. The extra rationale was what made it possible to judge recourse quality between models (Haiku was preferred in 5 of 6 cases where they differed). With Haiku's rates, the cost of the longer output is minimal, and latency stayed comparable to Sonnet's.
**Trade-off:** A highly experienced follow-up rep may not need the extra context. Less experienced reps, reviewers and evaluators benefit from it. A concise mode for experienced users is an option to revisit later.
**Takeaway:** Output length is a cost lever, but not the only consideration. On a low-cost model, the explanation is worth more than the tokens it costs, because it's what makes the agent's recommendation reviewable and trustworthy. Averages also hide outliers, the same way an SLA average can hide the slow cases a person actually waits on.

### D-014: Expand the denial category list from 6 to 12 to match real RCM root causes
**Date:** 2026-12-14
**Context:** The eval scenarios (built from real CARC/RARC combinations across BCBS TN, Michigan Medicaid and Noridian/Medicare) include root causes the original 6 categories couldn't express: registration (invalid member ID), coordination of benefits, wrong payer (SNF consolidated billing) and documentation (unanswered ADR, missing invoice).
**Decision:** Categories are now: authorization, referral, coding, billing_edit, eligibility, registration, coordination_of_benefits, wrong_payer, timely_filing, medical_necessity, documentation, patient_responsibility. *(billing_edit added 2026-12-14 for claims rejected as unprocessable for missing or invalid claim data, e.g. MA130, which are fixed by correcting and resubmitting rather than by recoding. referral added the same day for missing-referral denials such as CARC 288, tracked apart from authorization because the referring provider, not utilization management, resolves them.)* CARC lookup table extended with the new scenario codes.
**Alternatives:** Map the new cases into the original 6 (e.g. COB → eligibility, documentation → coding). Rejected, for the same reason as D-012: forcing answers into a taxonomy that can't express them hides real differences in what needs to happen next.
**Trade-off:** More categories mean more room for near-miss errors (e.g. registration vs. eligibility), in return for categories that point to distinct work queues and fixes.
**Takeaway:** The taxonomy is a product decision, not a technical detail. Categories should match the work queues and owners that act on them (front-end registration, COB, utilization management, HIM/documentation), so the agent's output can route work.

### D-015: Fix the tools, not the model: RARC lookup and code normalization
**Date:** 2026-12-14
**Context:** In the first 10-case eval, Haiku called `lookup_carc_code` with RARC codes (e.g. N30, MA04) and retried group-code variations (e.g. CO-27 vs. PR-27). Runs still completed in two turns, but the extra lookups added tool calls, tool results and tokens to each run. Haiku also had significantly longer latency, and appeared to cost more per case than Sonnet. That cost comparison is unreliable, though: the live log priced Haiku runs at Sonnet rates (see D-016). Re-check it with `summarize_log.py`. Other findings: Sonnet reported higher average confidence; Haiku differed from Sonnet on `appealable` in 3 cases, usually with a similar answer but more nuance.
**Decision:**
1. Add a `lookup_rarc_code` tool (switchable via `ENABLE_RARC_TOOL` / `--no-rarc`).
2. Make `lookup_carc_code` accept any form of the code (`CO-27`, `PR-27`, `27`, `CARC 27`) and return the group code's meaning.
3. Have it return a clear message when given a RARC ("this is a RARC; use lookup_rarc_code") instead of "Unknown code".
4. Tighten tool descriptions ("call once per denial; do not retry variations").
5. Log `rarc_tool` and lookups per run, so each configuration can be compared.
**Plan:** Re-run the eval with the RARC tool and caching on, then with caching off (`--no-cache`), and compare accuracy, lookups per case, turns, cost and latency against the first run.
**Observed (2026-12-15):** After the fixes, Haiku's latency matched Sonnet's despite more output tokens, and Haiku cost about 7% of Sonnet overall. Without the extra lookups, its lower per-token price shows through. Category accuracy was equal (22/24 each with cache on, 23/24 each with cache off).
**Takeaway:** How a tool is designed changes the agent's behavior. Vague tool contracts and unhelpful error messages turn into extra tool calls and tokens, and those turn into cost and latency, especially for smaller models. A cheaper model only saves money if the tools keep it efficient.

### D-016: One price table, keyed by model, shared by every script
**Date:** 2026-12-14
**Context:** The agent's live cost column used a single set of price constants (Sonnet's). When the eval script switched `MODEL` to Haiku, Haiku runs were still priced at Sonnet rates in `agent_log.csv`, roughly 20× too high. `summarize_log.py` recalculated correctly from its own price table, so the two could disagree.
**Decision:** Move prices into `pricing.py` (one entry per model). Both `phase0_agent.py` and `summarize_log.py` import from it. The logged cost is blank for any model without a price entry, rather than guessed.
**Alternatives:** Keep editing four constants whenever the model changes. Rejected, because it already failed once, silently.
**Takeaway:** A switch that changes one setting (the model) has to change everything that depends on it (the price). Keep reference data in one place: the same lesson as D-011 and `VALID_CATEGORIES`. Cost figures read from the live log before this fix should be recalculated before they're used.

### D-017: Haiku 5.5 as the default triage model
**Date:** 2026-12-15
**Context:** Exercise 6 compared the models on 24 hard cases after the tool fixes (D-015), with an answer key reviewed and finalized by an experienced RCM professional.
**Evidence:**
- **Category accuracy:** equal (22/24 each with cache on, 23/24 each with cache off; 10/10 each on the original set).
- **Recourse quality:** in the 6 cases where the models differed on appealability or category, Haiku's answer was preferred in 5. It gave more nuanced, justified guidance on appeal vs. reconsideration vs. corrected-claim resubmission.
- **Cost:** Haiku cost about 7% of Sonnet (roughly 14× cheaper).
- **Latency:** about the same.
**Decision:** Use `claude-haiku-5-5` as the default model. Keep Sonnet available for comparison runs, and revisit if Phase 2 (outcome-based recourse, larger context) changes the picture.
**Alternatives:** Stay on Sonnet "to be safe." Rejected, because the evidence shows no accuracy benefit at about 14× the cost.
**Trade-off:** Results come from a small eval (24 cases, one run per configuration) and an unblinded single reviewer, so they need confirming at larger scale.
**Takeaway:** Choose the cheapest model that meets the quality bar, and prove it with an eval rather than assuming the larger model is better. Here, tool design (D-015) is what made the smaller model viable: before the fixes, Haiku's extra lookups erased its price advantage.

### D-018: Treat small accuracy differences as noise until runs are repeated
**Date:** 2026-12-15
**Context:** Accuracy was 22/24 with cache on and 23/24 with cache off for both models, and the cases missed differed between runs. Caching doesn't change what the model generates, so the difference is run-to-run variation.
**Decision:** Before drawing conclusions from differences of one or two cases, repeat each configuration (e.g. 3 runs) and report the range. Track which cases flip between runs; they point to ambiguous context or labels.
**Takeaway:** Agent outputs vary from run to run. An eval reports a range, not a single number, the same way an SLA reports a percentile rather than one measurement.

### D-019: Save the full structured output for every run
**Date:** 2026-12-15
**Context:** The `record_triage` output existed only in memory. The terminal showed a formatted, pipe-delimited summary of 5 of the 7 fields, and `agent_log.csv` recorded only that `record_triage` was called. Inspecting the actual output meant printing it by hand.
**Decision:** Append each run's full output to `triage_output.jsonl` (one JSON object per line: timestamp, `run_id`, model, input, results). Print the structured output in the terminal as well as the summary. The file is generated output and stays out of git.
**Takeaway:** Keep the decision, its inputs and its cost together and traceable. `run_id` joins each recommendation to its telemetry. This is what an audit trail and a future worklist or dashboard will need.

---

## Open questions
- What confidence threshold, if any, would justify skipping human review for a category? *(Needs Phase 4 evals.)*
- For recourse history: what lookback window and minimum sample size count as "recent, similar" evidence? How similar is similar enough (same payer + code + service type, or also plan or region)?
- Which denial category should be the first to go end to end in Phase 2? *(Leaning toward authorization.)*
- DuckDB or Snowflake for Phase 1? *(Snowflake would add Openflow experience; DuckDB is faster to set up.)*
