# E6 context budget

Status: DRAFT — written by Claude Code on 2026-12-11 while Asmit was offline. Every choice below is a proposal.
The runner refuses until Asmit reviews this file, changes the line above to `Status: registered`, and commits it
(CLAUDE.md rule 8). Nothing has been run.

```
Experiment: E6 Context budget
Arms: full lineage subgraph | compacted summary | k-hop neighbourhood | none.
Metrics: accuracy vs tokens; facts destroyed by compaction (from truth).
NOT BUILT: compaction and subgraph-delivery modes of the context server. Lowest priority after E2, E7 (cut order).
```
