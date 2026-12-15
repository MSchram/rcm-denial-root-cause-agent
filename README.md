# Denial Desk

**An AI agent for healthcare revenue cycle denial triage, built on the Claude Platform.**

Denial Desk reads claim denial data, classifies each denial by root cause, checks payer rules, and recommends the next best action: appeal, correct and resubmit, or write off. The agent recommends; a person decides. It never submits, sends or writes off anything on its own.

> **Status:** Phase 0 (agent fundamentals) complete. Phase 1 (data foundation) next. All data is **synthetic**, and no PHI is used anywhere in this project.

---

## Why this project

Denials are one of the most expensive and labor-intensive parts of the revenue cycle. Most teams still work them from worklists, one at a time. This project looks at where an agent can take on the repetitive triage work and where human judgment, governance and auditability still have to stay in charge.

It's also a hands-on way for me to learn agent architecture. I come from 20+ years in healthcare RCM, BI and data platforms. I measure this agent the way I'd measure any production system: accuracy, cost per transaction, observability and controls.

## What it does

| Capability | Description |
|---|---|
| Root-cause classification | Sorts denials (CARC/RARC) into authorization, coding, eligibility, timely filing, medical necessity or patient responsibility |
| Payer rule lookup | Checks a payer policy store to judge whether a denial can be appealed |
| Next-action recommendation | Returns structured JSON: `category`, `appealable`, `confidence`, `next_action`, `rationale` |
| Appeal drafting *(planned)* | Drafts an appeal letter for a person to review |
| Natural-language queries *(planned)* | Lets you ask questions such as "Which payers grew CO-197 denials last quarter?" through an MCP server |

## Architecture

```
 Synthetic claims & remits ──▶ Data store (DuckDB / Snowflake)
                                      │
                               MCP server (C# / .NET)   ◀── planned
                                      │
 User / worklist ──▶ Agent loop (Claude) ──▶ Tools: lookup_carc_code,
                          │                       get_payer_policy,
                          │                       get_denial, draft_appeal
                          ▼
                Structured recommendation ──▶ Human decision ──▶ Audit log
                          │
                          ▼
              Telemetry: tokens, latency, tool calls, cost per denial
```

## Roadmap

- [x] **Phase 0: Fundamentals.** Agent loop, tool calling, structured output, token logging, first evals
- [ ] **Phase 1: Data foundation.** Synthetic claims and remits (Synthea / CMS synthetic data), denial data model, payer-specific recourse-outcome history, data quality checks
- [ ] **Phase 2: Triage agent.** Multiple tools, payer policy lookup, evidence-based recourse (appeal vs. reconsideration chosen from recent payer-specific success rates), human approval step
- [ ] **Phase 3: MCP integration.** C# MCP server exposing denial data; natural-language queries from Claude Desktop
- [ ] **Phase 4: Production readiness.** Eval suite (50–100 labeled cases), observability, cost model compared with manual FTE effort, role-based tool access, audit logging
- [ ] **Phase 5: Stretch.** Separate triage and appeal agents; worklist prioritization

## Design principles

1. **Human in the loop.** The agent recommends and a person decides.
2. **Measure it, don't assume it.** Every prompt or model change is checked against the eval set.
3. **Track unit economics.** Cost per denial worked is a first-class metric.
4. **Build in observability from day one.** Every tool call, token count and decision is logged.
5. **Synthetic data only.** No PHI, ever.

## Results

**Phase 0 (complete).** Full details are in [`results/phase0_summary.md`](results/phase0_summary.md).

| Metric | Sonnet 5.5 | Haiku 5.5 |
|---|---|---|
| Category accuracy, 24 hard cases | 92–96% | 92–96% |
| Recourse guidance preferred in review (where models differed) | 1 of 6 | 5 of 6 |
| Relative cost per denial | 1.0× | ~0.07× |
| Latency | about the same | about the same |
| Cost reduction from prompt caching | 34% | 27% |

**Decision:** Haiku 5.5 is the default model (see [D-017](DECISIONS.md)).

## Getting started

```bash
git clone <repo-url> && cd denial-desk
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY="sk-ant-..."               # Windows PowerShell: $env:ANTHROPIC_API_KEY="sk-ant-..."
python phase0_agent.py                              # single triage run
python eval_agent.py eval_cases_hard.xlsx claude-sonnet-5-5 claude-haiku-5-5   # evaluation
python summarize_log.py agent_log.csv 1             # cost, tokens, latency by configuration
```

## Repository contents

| File | Purpose |
|---|---|
| `phase0_agent.py` | The agent: tool loop, CARC/RARC lookups, structured output, telemetry |
| `pricing.py` | Model prices (single source for all cost calculations) |
| `eval_agent.py` | Runs labeled cases from Excel through one or more models and scores accuracy |
| `summarize_log.py` | Rolls the telemetry log up into cost, tokens, turns and latency per configuration |
| `eval_cases.xlsx` | 10 baseline denial scenarios (BCBS TN, Michigan Medicaid, Noridian/Medicare) |
| `eval_cases_hard.xlsx` | 24 harder cases, reviewed by an experienced RCM professional, with label rationale |
| `results/phase0_summary.md` | Phase 0 results and findings |
| `DECISIONS.md` | Design decisions and trade-offs |

## Decision log

Key design decisions and trade-offs are recorded in [`DECISIONS.md`](DECISIONS.md).

## About

Built by **Michael Schram**, a healthcare technology leader in RCM platforms and data products. [LinkedIn](#)

*This is a personal learning project. It is not affiliated with any employer and not intended for clinical or production use.*
