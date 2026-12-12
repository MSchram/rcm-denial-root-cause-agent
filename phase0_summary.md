# Phase 0 Results: Cost by Model and Prompt Caching

**Date:** 2026-12-12
**Task:** Triage 2 synthetic denials (CO-197, CO-29) per run, using two tools (`lookup_carc_code`, `record_triage`).
**Method:** 5 runs per configuration, averaged. Costs recalculated from token counts at published per-million-token prices.

| Configuration | Model | Cache | Avg tokens (in / out)* | Cost per run | Cost per denial | Cost per 10,000 denials |
|---|---|---|---|---|---|---|
| Baseline | Sonnet 5.5 | off | 1,991 / 522 | $0.00921 | $0.00460 | $46.03 |
| Cached | Sonnet 5.5 | on | 6 / 536 | $0.00610 | $0.00305 | $30.52 |
| Small model | Haiku 5.5 | off | 1,991 / 951 | $0.00067 | $0.00034 | $3.37 |
| Small model, cached | Haiku 5.5 | on | 6 / 894 | $0.00049 | $0.00025 | $2.47 |

\* With caching on, "in" counts only tokens that were *not* cached. Cache write and read tokens are billed separately and are included in the cost.

## Findings

1. **Caching cut cost per run by 34% on Sonnet and 27% on Haiku.** The output was unchanged, since caching only affects input processing.
2. **Output tokens limit what caching can save.** Output is never cached and was 57% of Sonnet's baseline cost and 71% of Haiku's. That puts a hard ceiling on caching savings.
3. **Haiku was about 13–14× cheaper than Sonnet** for the same configuration, and about 19× cheaper with both optimizations (Haiku with caching vs. Sonnet without). Haiku produced about 80% more output tokens than Sonnet, which offset part of its price advantage.
4. **Accuracy has not been compared yet.** These are cost results only. The model choice depends on whether Haiku meets the accuracy target on the eval set (Exercise 6).

## Behavior observations

5. **The models disagreed on appealability for CO-29 (timely filing), consistently.** Haiku returned `appealable: false` and recommended **reconsideration**. Sonnet recommended an **appeal if the filing dates line up**. Both are defensible. The disagreement shows that a true/false `appealable` field can't express *conditional* recourse or the *route* (appeal vs. reconsideration). This is a schema design problem, not simply a model error.
6. **Latency follows output length.** Haiku was faster on the lookup turns (short output) but slower on `record_triage` (long output). Because it wrote about 80% more tokens, its overall latency was a little higher than Sonnet's.
7. **Output varies from run to run.** One uncached Haiku run had a spike in both output tokens and latency on `record_triage`. With 5 runs per configuration, a single outlier noticeably shifts the averages.

## Next steps
- Choose recourse from evidence: add a `get_recourse_history` tool so the agent recommends appeal vs. reconsideration based on recent payer-specific success rates, and take eval answers from that history (see D-012).
- Report median and maximum alongside averages; log the `record_triage` content to examine outliers.
- Run the 10-case eval on both models and add an accuracy column.
- Try tightening the output (shorter rationale, a capped `max_tokens`), since output is now the largest cost.
- Re-measure caching in Phase 2, when the stable context grows.
