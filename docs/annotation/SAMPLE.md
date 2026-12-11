# T1 annotation sample (draft)

Drawn 2026-12-11 by `python -m tools.t1_sample`: seed 20261211, 10 of the 227 dbt models with 8 to 45 lines among
629 models in cal-itp/data-infra at commit 987ba6e7aeef92f72c9361e908b0e0b7c85ea391 (clone in raw/corpus,
gitignored; pointer-only under ADR-008: paths and our labels only, never its code).

**Labels: `labels/pass1.jsonl`, 84 edges over 10 items, 9 marked uncertain. Every label is `model-only`:
written by Claude Code (Opus 5.5) on 2026-12-11 at Asmit's request while offline, under the DRAFT guidelines,
by reading the SQL (not by running a parser, so C3 can later be scored against them without circularity).
None is human-verified, so this is not T1 truth and DQ12 fails until a human verifies them.**

No second pass was written: a second pass by the same model in the same session would agree with itself and
measure nothing. Next steps for a human: verify or correct each label (change `origin` to `model-prelabelled`
when verified, `human-only` for labels you add), expand the uncertain `SELECT *` edges using the upstream
schemas, then do the 20% second pass per GUIDELINES.md §6 and record disagreements in ADJUDICATION.md.

Note on the guidelines: these items surfaced cases the draft does not rule on yet: UNNEST of arrays (labelled
`transformation`), surrogate-key hashes of several columns (`transformation` from each), QUALIFY (labelled
`filter`), and dbt macros whose SQL lives elsewhere (labels marked uncertain where the macro was not read).

## Model verification pass (2026-12-11, on owner instruction)

All 84 pass-1 labels were re-checked edge by edge against the SQL at 987ba6e and the bodies of the macros they
use (`get_latest_schedule_data`, `trim_make_empty_string_null`, `generate_surrogate_key`). No label was
changed: every edge, type and filter matched. The 9 uncertain `SELECT *` edges stay uncertain; expanding them
needs the upstream models' column lists. A blind pass 2 over 3 items (34 edges) agreed fully (F1 1.0, kappa
1.0). Both passes are by the same model, so this is consistency, not independent agreement. `origin` stays
`model-only` because no human has verified the labels; DQ12 keeps failing until one does.

## Owner verification (2026-12-11)

Asmit supplied `pass1_verified.jsonl` with all 84 labels set to `model-prelabelled` (model suggested, human
verified, GUIDELINES.md §1). Two edges changed from uncertain to certain after reading the
`get_latest_dense_rank` macro: `ts` is a filter (QUALIFY on DENSE_RANK ordered by ts) and `dt` a group_by
(PARTITION BY dt). Pass 2 was left as written, so it stays blind. These labels are T1.
