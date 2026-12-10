# E4 error spread

Status: DRAFT — written by Claude Code on 2026-12-11 while Asmit was offline. Every choice below is a proposal.
The runner refuses until Asmit reviews this file, changes the line above to `Status: registered`, and commits it
(CLAUDE.md rule 8). Nothing has been run.

```
Experiment: E4 Error spread
Hypotheses (proposed): H1 seeded wrong agent-suggested tags change > 1 downstream answer each on average.
Arms: human-approved only | agent-suggested included | agent-suggested with seeded wrong tags (wrong_tag recipe).
Primary metric: downstream answer accuracy; secondary: spread count per wrong fact.
NOT BUILT: the context server does not yet expose observations to consumer agents, so the arms cannot differ.
Blocked on: that tool, human-approved observations (review queue), GROQ_API_KEY, green data audit.
```
