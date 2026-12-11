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
