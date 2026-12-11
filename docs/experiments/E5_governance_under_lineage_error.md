# E5 governance under lineage error

Status: registered
Registered 2026-12-11 by the model reviewer on the owner's instruction ("Do it yourself everything"); the owner
did not review the choices below. Changing anything below after this commit needs a dated amendment (rule 8).

```
Experiment: E5 Governance under lineage error
Date / commit: 2026-12-11 / registered on top of 24effad
Hypotheses (directional, proposed):
  H1 Propagation over extracted-ol lineage alone misses most propagated PII columns (recall < 0.5), because
     OpenLineage declares no lineage for dbt models (observation 2026-12-11, notebook).
  H2 Propagation over parsed-sql lineage reaches recall >= 0.9 with precision >= 0.9.
  H3 With policies enforced, agents reading through the context server hit >= 1 PII exposure (policy allowed a
     read only because a tag failed to propagate) in the extracted-ol arm and 0 in the truth-lineage arm.
Primary metric and unit: PII exposure events per 100 agent questions; unit = question.
Secondary: propagation P/R/F1 per lineage arm (unit = (column, tag)); over-blocking rate (false denials).
Arms (lineage the tags propagate over): truth lineage (oracle) | parsed-sql | extracted-ol | parsed-sql with
  synthetic faults (C9 fault injector, recipe ids recorded).
Data and tier: T2 Estate; truth = manifest pii/propagates_to + column edges at the registration commit.
Seeds: question sampling 20261211. Repeats: deterministic propagation once; agent runs 2x per arm.
Models: Groq (ids fixed at registration). Blocked on GROQ_API_KEY for the agent part; the propagation part
  needs no model.
Analysis plan: point estimates; percentile bootstrap over questions; negative results reported.
Exclusions (decided now): questions whose checker fails on truth are dropped before any arm runs.
Threats to validity: one small Estate; policy rules written by the same author as the truth spec.
```

## Amendment 1 (2026-12-11, before any E5 run; registered on top of aadbe04)
Found on re-review by the model reviewer, on the owner's instruction: the registration said "ids fixed at
registration" but fixed none. Fixed now, before anything ran:
- Model: openai/gpt-oss-20b on Groq, temperature 0 (same as E2 and E7); id re-checked on the run day, and if
  it is deprecated the run waits for a further amendment rather than silently switching.
- The "truth lineage (oracle)" arm runs under the conditions of ADR-026 (built per run in the bundle, context
  facts only, oracle: source refs, guarded agent process).

## Amendment 2 (2026-12-11, before any E5 score; registered on top of d565280)
The fault arm's recipe was not fixed. Fixed now: C9 `drop_edge`, n = 15, seed 20261211 (same as E7), applied
to a logical copy of the lakehouse; injection log kept with the result. Propagation arms are computed by
running the C7 propagation over each arm's lineage alone (truth = manifest column edges; parsed-sql and
extracted-ol = the lakehouse's current lineage_column edges of that provenance), so they do not mix.
H3 (agent exposure through the context server) needs an agent harness for E5 that is not built; it is not
scored until a further amendment, and is reported as not run.
