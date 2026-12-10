# E1 lineage accuracy — OpenLineage provider capture on the T2 Estate

Status: DRAFT — written by Claude Code on 2026-12-11 while Asmit was offline. Every choice below is a proposal.
`make score` refuses to run until Asmit reviews this file, changes the line above to `Status: registered`,
and commits it (CLAUDE.md rule 8). Nothing has been scored.

```
Experiment: E1 Lineage accuracy (first slice: OpenLineage provider events only; C3, query-log and runtime
            capture join when they exist, each under its own preregistration amendment)
Date / commit: to fill at registration
Hypotheses (directional, proposed):
  H1 Column-level F1 of OL capture on the Estate is below 0.5 overall.
  H2 SQL-operator tasks (sql-operator-supported, multi-statement-sql) score higher table-level recall than
     every other coverage tag.
  H3 Python black-box, custom-operator and Bash/dbt tasks have table-level recall 0.
  H4 multi-statement-sql has a higher over-approximation rate than sql-operator-supported.
Primary metric and unit: micro column-level F1 over all Estate tasks, unit = column edge; CI by task bootstrap.
Secondary metrics (exploratory): table-level P/R/F1; per coverage tag and per task; over-approximation rate;
  transformation-type agreement on matched edges where the event states a type.
Arms: one capture source (extracted-ol). No agents, no model.
Data and tier: T2 Estate (docs/data_cards/olist.md, docs/data_cards/faker.md); truth = manifest built from
  estate/spec at the registration commit, verified by DQ8. Events from one `make run`, named at run time.
Question bank version + hash: n/a (no questions in E1).
Models: none. Seeds: bootstrap seed below. Repeats: 3 independent `make run`s; report each and their spread
  (capture is expected to be deterministic; any difference is itself reported).
Sample size and why: fixed by the Estate: 16 tasks, the manifest's column edges. No power analysis; the CI
  says how much the task sample constrains the estimate.
Analysis plan: percentile bootstrap 95% CI over tasks (resampling unit = task, see config). No hypothesis
  tests; H1-H4 are judged by the point estimate and whether the CI excludes the threshold. No correction
  family (descriptive).
Exclusion rules (decided now): only COMPLETE events of the registered run; tasks with no declared outputs
  contribute only false positives; file datasets count at table level; datasets outside the Estate
  namespace are ignored and their count is reported.
Threats to validity: one Estate (Olist), one Airflow and provider version; truth is by construction (T2),
  not human annotation (T1 is a separate tier, scored separately); task-level bootstrap with 16 tasks is
  coarse; the scorer is written by the same project as the Estate (mitigated by DQ8 and fixture tests).
What result would change my mind: if column F1 >= 0.8 overall, the "metadata lies" premise needs a harder
  Estate or the E2 effect will be small; reported either way.
```

```yaml
# machine-read by estate/score/e1.py
seed: 20261211
bootstrap_resamples: 2000
runs_required: 3
```
