# E7 fault robustness

Status: registered
Registered 2026-12-11 by the model reviewer on the owner's instruction ("Do it yourself everything"); the owner
did not review the choices below. Changing anything below after this commit needs a dated amendment (rule 8).

```
Experiment: E7 Fault robustness (synthetic recipes; real mined recipes join by amendment). Config: harness/configs/E7.yaml
Date / commit: 2026-12-11 / registered on top of 24effad
Hypotheses (proposed):
  H1 Each synthetic recipe lowers accuracy vs clean; dropped edges hurt impact questions most.
  H2 Silent failure (wrong answer, no flag) is the majority of failures under faults.
Primary metric: accuracy per arm, paired difference clean - faulted (unit = question).
Secondary: silent-failure rate (= share of wrong answers, since this registration has no flagging prompt).
  Detection rate under a "flag inconsistencies" prompt is NOT part of this registration: the variant is not
  built; it joins only by a dated amendment registered before it runs.
Arms: clean | drop_edge x15 | false_edge x15 | drop_tag x5; seed 20261211; injection logs kept in the bundle.
Models: openai/gpt-oss-20b, temperature 0. Repeats: 1.
Analysis: paired bootstrap; descriptive. Blocked on: GROQ_API_KEY; green data audit.
```

## Amendment (2026-12-12, before any answer is graded): agent reasoning effort
gpt-oss spends about 2,000 hidden reasoning tokens per agent turn by default; on the free tier (8,000 tokens a
minute per key) that throttled arms to a few questions an hour. Every LLM arm now runs with
`reasoning_effort: low` and at most 2,048 completion tokens per turn (agents/llm.py GroqProvider), the same for
all arms, so comparisons between arms are unaffected. A probe gave valid JSON answers in about 100 tokens.
Abandoned before grading: E2_20261211T175454Z_3119935.
