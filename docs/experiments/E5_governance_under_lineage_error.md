# E5 governance under lineage error

Status: DRAFT — written by Claude Code on 2026-12-11 while Asmit was offline. Every choice below is a proposal.
`python -m estate.score.e5` refuses until Asmit reviews this file, changes the line above to
`Status: registered`, and commits it (CLAUDE.md rule 8). Nothing has been scored.

```
Experiment: E5 Governance under lineage error
Date / commit: to fill at registration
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
