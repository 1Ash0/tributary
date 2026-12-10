# EXPERIMENTS.md

All experiments: preregistered (template below), run by the harness, tier-labelled, reproducible from a result bundle. Primary metrics are decided before running. Secondary analyses are labelled exploratory.

## Common settings
- Models: Groq free tier (ADR-015), exact model id and date recorded, raw responses kept; temperature 0; fixed seeds; each item repeated k times (k in prereg) to measure nondeterminism.
- Unit of analysis stated per experiment (edge, column, question).
- Confidence intervals: bootstrap (10,000 resamples, percentile or BCa), resampling at the correct unit (e.g. by Dag or by question, not by edge, when items cluster).
- Paired binary outcomes (same question, two arms): McNemar's exact test.
- Multiple comparisons: Benjamini–Hochberg at q = 0.05 within each experiment family.
- Report per tier and per stratum; never pool tiers.

## E1 Lineage accuracy
- Question: how accurate is captured lineage, per capture source and per operator type?
- Sources compared: OpenLineage provider events; Tributary SQL engine (C3); query-log lineage; runtime capture (C2).
- Truth: T2 manifest (Estate), T1 annotations (corpus).
- Metrics: edge precision, recall, F1 at table and column level; transformation-type accuracy on matched edges; per-operator and per-SQL-construct breakdown; over-approximation rate (edges reported but false).
- Primary: column-level F1 per capture source on T2.

## E2 Cost of lineage error (headline)
- Arms: true context | captured context | no context. Same agent, same model, same questions.
- Metric: answer accuracy by checker; paired comparisons true vs captured.
- Primary: accuracy(true) − accuracy(captured), with CI.

## E3 Enrichment quality
- Agents: descriptions (rubric + checker where possible), PII classification, term linking.
- Metrics: precision/recall/F1; calibration (reliability diagram, ECE); effect of model size (two sizes minimum).

## E4 Error spread
- Setup: consumer agents read metadata written by enrichment agents. Compare arms: human-approved only | agent-suggested included | agent-suggested with seeded wrong tags.
- Metrics: downstream answer accuracy; how many answers each wrong fact affects (spread count).

## E5 Governance under lineage error
- Setup: PII propagates along captured vs true lineage; agents query with policies enforced.
- Metric: PII exposure events where policy allowed access only because a tag failed to propagate. Also over-blocking rate (false denials).

## E6 Context budget
- Arms: full lineage subgraph | compacted summary | retrieved neighbourhood (k hops) | none.
- Metrics: accuracy vs tokens used; which facts compaction destroyed (from truth).

## E7 Fault robustness
- Faults: real recipes (mined history) and synthetic; applied to captured metadata.
- Metrics: answer accuracy under fault; silent-failure rate (wrong answer with high stated confidence); detection rate when the agent is asked to flag inconsistencies.

## Preregistration template (`docs/experiments/E<n>_<slug>.md`)
```
Experiment: E<n> <name>
Date / commit:
Hypotheses (directional):
Primary metric and unit:
Secondary metrics (exploratory):
Arms:
Data and tier (with data card links):
Question bank version + hash:
Models (name, digest, quantization), temperature, seeds, repeats k:
Sample size and why (power or practical bound):
Analysis plan (tests, CI method, correction family):
Exclusion rules (decided now):
Threats to validity:
What result would change my mind:
```
