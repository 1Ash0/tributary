# E3 enrichment quality — PII classifier and glossary linker on the T2 Estate

Status: DRAFT — written by Claude Code on 2026-12-11 while Asmit was offline. Every choice below is a proposal.
`python -m estate.score.e3` refuses to run until Asmit reviews this file, changes the line above to
`Status: registered`, and commits it (CLAUDE.md rule 8). Nothing has been scored.

```
Experiment: E3 Enrichment quality (agents: PII classifier, glossary linker; description writer exploratory)
Date / commit: to fill at registration
Hypotheses (directional, proposed):
  H1 The LLM PII classifier has higher recall than the name-regex baseline on propagated PII columns
     (columns whose names differ from the source, e.g. stg.sellers.contact_email vs pii.*).
  H2 Both arms have precision >= 0.8.
  H3 The LLM arm's stated confidence is miscalibrated: ECE > 0.1.
  H4 The larger model has higher glossary-link F1 than the smaller model.
Primary metric and unit: PII F1, unit = column; CI by column bootstrap.
Secondary metrics: PII precision/recall; ECE + reliability table; glossary-link P/R/F1 (unit = term for the CI);
  per-kind PII confusion (exploratory).
Arms: (a) rules: name-regex-v1 (agents/enrichment/agents.py RULES), no LLM;
      (b) groq small: openai/gpt-oss-20b; (c) groq large: openai/gpt-oss-120b. Temperature 0. Same prompts
      (prompt hashes recorded per observation). Model ids are checked on the Groq deprecation page on the run day.
Data and tier: T2 Estate; truth = manifest `pii` (+ `propagates_to`) and `glossary.links`, built from estate/spec
  at the registration commit. Agents see only crawled columns, declared terms/definitions and <=5 sample values
  (withheld for Olist review tables, ADR-010).
Question bank: n/a. Seeds: bootstrap 20261211, 2000 resamples. Repeats: 2 runs per LLM arm (report both;
  temperature 0 may still vary).
Sample size and why: fixed by the Estate: 195 crawled columns, 30-ish PII positives, 8 terms. The term-level
  CI will be wide; H4 is reported as descriptive only.
Analysis plan: point estimate + percentile CI; no significance tests; negative results reported.
Description writer: no T2 truth exists for descriptions; scored only by a human rubric (accurate / vague /
  wrong) on a seeded 30-column sample, reported separately and labelled human-judged.
Blocked on: GROQ_API_KEY (no live run possible without it); a fully green `make data-audit` (rule 2).
```
