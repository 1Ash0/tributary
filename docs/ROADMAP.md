# ROADMAP.md

Rule: a milestone is done only when its exit criteria are met with real numbers and a demo. Do not start the next milestone early. Pace assumption: 2–3 hours/day alongside the semester; total 6–8 months.

| M | Build | Gates required before building | Exit criteria |
|---|---|---|---|
| M0 Prior art & data (1–2 wks) | PRIOR_ART.md pass; verify every `verify-M0` source; write data cards; fix the Estate spec; ADR-001..00x | G01 G05 | Every novelty claim upgraded or cut; every source carded or dropped; spec reviewed |
| M1 Estate + Capture + E1 | C1, C2, scoring for E1, annotation of T1 sample, minimal break-the-pipeline view | G02 G03 G04 G06 G07 G08 G09 G10 G11 | `make data-audit` green incl. DQ8 and DQ12; E1 results with CIs per tier; **first public post** |
| M2 Lineage engine + Lakehouse | C3, C4 | G12 G13 G14 G15 G16 G17 G18 | C3 scored in E1; time-travel lineage queries with provenance correct vs truth |
| M3 Workflows + Enrichment | C5, C6, E3 | G19 G20 G21 G22 | Crash-resume test passes; E3 results with calibration |
| M4 Governance + Context server | C7, C8 | G23 G24 G25 G26 | Policy-checked, traced, lineage-recorded agent access; propagation scored |
| M5 Harness + headline results | C9, E2 E4 E5 E6 E7 | G27 G28 G29 G30 | Preregistered experiments run; result bundles; honest write-up of each |
| M6 Playground + write-up | C10, report, posts, upstream issues | G31 G32 | Site live on GitHub Pages; report published; ≥1 upstream issue/PR filed with evidence |

## Cut order if behind schedule
1. C5 Temporal → plain Python retries (ADR).
2. Time-travel slider in the playground.
3. E6, then E7.
4. Second data domain (NYC TLC).
Never cut: data quality gates, truth verification (DQ8), E1, E2.

## Weekly ritual
- Update `docs/notebook/` with what was built, what broke, what was learned.
- Update the gate ledger in LEARNING.md.
- One honest status line: on track / behind (by how much) / cutting what.
