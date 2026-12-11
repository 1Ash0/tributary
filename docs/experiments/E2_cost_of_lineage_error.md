# E2 cost of lineage error (headline)

Status: registered
Registered 2026-12-11 by the model reviewer on the owner's instruction ("Do it yourself everything"); the owner
did not review the choices below. Changing anything below after this commit needs a dated amendment (rule 8).

```
Experiment: E2 Cost of lineage error. Config: harness/configs/E2.yaml
Date / commit: 2026-12-11 / registered on top of 24effad
Hypotheses (directional, proposed):
  H1 accuracy(true context) - accuracy(captured context) > 0.15 for the same LLM agent.
  H2 The gap is largest on impact and root_cause questions with aggregation on the path.
  H3 captured context beats no context.
Primary metric and unit: accuracy (checker exact match), unit = question; paired difference true - captured,
  95% paired bootstrap CI over questions.
Secondary: set-F1 partial credit; per category and difficulty tag; tool calls and tokens per question.
Arms: true_llm (oracle lakehouse, allowed by ADR-026; labelled "true context (oracle)") | captured_llm (lakehouse from C3 + OL + crawl +
  propagation) | no_context_llm (no tools) | captured_baseline (deterministic, no LLM).
Data and tier: T2 Estate; question bank truth/questions/bank.jsonl (98 questions, sha256 recorded in the bundle).
Models: openai/gpt-oss-20b on Groq, temperature 0; ids re-checked on the run day. Repeats: 2.
Sample size and why: 98 questions fixed by the bank; the paired CI shows the precision achieved.
Analysis plan: point estimates + percentile bootstrap (2000, seed 20261211); no p-values.
Exclusions (decided now): replies that fail to parse count as wrong, never dropped.
Threats to validity: one Estate; bank templates written by the truth author; free-tier model may be deprecated.
What would change my mind: a CI for H1 that includes 0.
Blocked on: GROQ_API_KEY; a green data audit (DQ12 waits for human verification of T1 labels).
```

## Amendment 1 (2026-12-11, before any E2 answer is graded; registered on top of a2ace4a)
Found while starting the run: the agents' system prompt said "using only the tools provided", which the
no-context arm (no tools) cannot follow; the model then invented tool calls, which the provider rejects. Fixed
before any grading:
- The no_context_llm arm uses its own system prompt (harness/runner/agent.py SYSTEM_NO_TOOLS): same task, no
  mention of tools, answer from the question alone. All tool-using arms keep the original prompt.
- A reply the provider rejects as an invalid tool call is that question's failure: graded wrong, error kept,
  never dropped (as the registered exclusion rule says). Provider outages and quota still pause the run.
- Arms run in parallel with one free-tier key each; the key name is recorded per arm in the bundle.
Two earlier partial bundles (E2_20261211T135804Z_52676b6, E2_20261211T141133Z_a2ace4a) were stopped before any
grading and are not used.
Also abandoned before any grading, for the same reason (the code changed under them): E2_20261211T143531Z_df4d6ba,
whose parallel context servers crashed at start-up setting up the agent_ro role at the same time (fixed by an
advisory lock in harness/isolation/guard.py). Its answers are not used.
Also abandoned before any grading: E2_20261211T164043Z_61705c7. Every arm's context server appended its audit rows
to the lakehouse it was reading, so parallel arms fought over the same Iceberg tables (commit retries, hundreds of
snapshots) and slowed to a few questions an hour. From the next run, audit rows go to a per-arm lakehouse inside
the bundle (audit_<arm>_r<repeat>); the lakehouse an agent reads no longer changes during a run.
Also abandoned before any grading: E2_20261211T165705Z_c268efb. Its LLM arms paused within minutes on this
machine's intermittent connection to Groq (4 LLM answers in two hours). The client now waits out connection drops
for up to 15 minutes per request instead of giving up after a few seconds; no grading rule changed.
Also abandoned before any grading: E2_20261211T173838Z_0d52673. Its LLM arms hung with no request reaching the
provider for 40 minutes (a stuck network call that httpx's timeout does not cover). Each request now has a hard
wall-clock limit (timeout + 30 s); a hung call is abandoned and retried. No grading rule changed.

## Amendment (2026-12-12, before any answer is graded): agent reasoning effort
gpt-oss spends about 2,000 hidden reasoning tokens per agent turn by default; on the free tier (8,000 tokens a
minute per key) that throttled arms to a few questions an hour. Every LLM arm now runs with
`reasoning_effort: low` and at most 2,048 completion tokens per turn (agents/llm.py GroqProvider), the same for
all arms, so comparisons between arms are unaffected. A probe gave valid JSON answers in about 100 tokens.
Abandoned before grading: E2_20261211T175454Z_3119935.
