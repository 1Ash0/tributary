# E7 fault robustness

Status: DRAFT — written by Claude Code on 2026-12-11 while Asmit was offline. Every choice below is a proposal.
The runner refuses until Asmit reviews this file, changes the line above to `Status: registered`, and commits it
(CLAUDE.md rule 8). Nothing has been run.

```
Experiment: E7 Fault robustness (synthetic recipes; real mined recipes join by amendment). Config: harness/configs/E7.yaml
Hypotheses (proposed):
  H1 Each synthetic recipe lowers accuracy vs clean; dropped edges hurt impact questions most.
  H2 Silent failure (wrong answer, no flag) is the majority of failures under faults.
Primary metric: accuracy per arm, paired difference clean - faulted (unit = question).
Secondary: silent-failure rate; detection rate when asked to flag inconsistencies (prompt variant, not built yet).
Arms: clean | drop_edge x15 | false_edge x15 | drop_tag x5; seed 20261211; injection logs kept in the bundle.
Models: openai/gpt-oss-20b, temperature 0. Repeats: 1.
Analysis: paired bootstrap; descriptive. Blocked on: GROQ_API_KEY; green data audit.
```
