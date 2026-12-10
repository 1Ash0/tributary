# Data card: gitlab-analytics
Status: **UNAVAILABLE (M0).** Confirmed 2026-11-29 by Asmit: logged out, GitLab demands sign-in; logged in, the project URL returns 404. The project is private, removed or moved. Treat as dropped unless a public mirror or successor is found. Do not use, mine or annotate.

- Source URL: https://gitlab.com/gitlab-data/analytics (the GitLab Data Team repo; the GitLab handbook and dbt community posts link to it as public)
- License / terms (quote the clause that permits this use): PENDING. DATA.md says "MIT per GitLab"; no LICENSE file has been read. Must read the repository's LICENSE and any per-directory terms before use.
- Access check, 2026-11-29 (from Asmit's machine, unauthenticated):
  - Web fetch of the repo URL redirected to the GitLab sign-in page.
  - `git ls-remote https://gitlab.com/gitlab-data/analytics.git` with prompts disabled: "could not read Username" (credentials requested).
  - GitLab API `GET /api/v4/projects/gitlab-data%2Fanalytics`: `404 Project Not Found`.
  - Together these mean: anonymous access is not available from here. The project may be private now, moved, renamed, or blocking automated clients. Not yet distinguished. Older third-party pages (a 2019 dbt Discourse post, the HN thread, the current handbook) still link to it as if public.
  - Next step for Asmit: open the URL in a normal logged-out browser window. If it loads, report the result and I will retry from the repo's current location. If not, search for a mirror or successor, or drop the source.
- Retrieved on: not retrieved
- Version / commit: PENDING (pin a commit hash once reachable)
- sha256 of raw files: PENDING (record the commit hash plus a tarball hash)
- Tier: T1 (annotated subset), T3 (faults mined from git history)
- Schema (table, column, type, key, nullable): not applicable (code corpus). Planned extracts: `data/corpus/operator_mix.json`, annotation sample list, `harness/faults/real/` recipes.
- Row counts: PENDING (count of dbt models, Dags, usable commits)
- Null-rate bounds: not applicable
- Known biases and gaps:
  - Snowflake-dialect dbt models with heavy Jinja; may not compile offline. Compile feasibility is an open M0 test (see ROADMAP M0). If models cannot compile, annotate Jinja-free models only and record the selection bias here.
  - One company's code; operator mix reflects one team's habits.
  - May contain internal names (people, tables). Never copy personal data into the repo.
- Allowed uses (once unblocked): operator-mix mining, stratified annotation sample, schema-change history mining, static corpus for lineage scoring.
- Forbidden uses: redistributing the corpus unless the license allows it; any use that requires credentials to GitLab; running anything from it against real systems.

## Replacement candidates vetted 2026-11-29
Source list: InfuseAI/awesome-public-dbt-projects (CC0 list; last commit Dec 2023, so stale: it still lists the GitLab repo). License, activity and size below come from GitHub repo metadata read on 2026-11-29. LICENSE files themselves not yet read. None is carded; none may be used until it has its own card.

| Candidate | License (GitHub) | Activity / size | Airflow + dbt? | Verdict |
|---|---|---|---|---|
| cal-itp/data-infra | AGPL-3.0 (LICENSE read 2026-11-29) | pushed 2026-11-25; ~300 MB; 551 open issues+PRs | Yes: `airflow/` (Dags) and `warehouse/` (dbt, BigQuery), per the repo's own README | **Best structural match.** See `cal-itp-data-infra.md` and ADR-008 (decision for Asmit). AGPL is the problem: do not copy code into this repo or redistribute annotated copies. Use as a pinned-commit, pointer-only corpus (commit hash + file path + line range), and have Asmit confirm that reading is acceptable. BigQuery dialect, not Postgres. |
| duneanalytics/spellbook | Business Source License 1.1 (LICENSE read 2026-11-29) | pushed 2026-11-26; ~457 MB; 1,528 stars | dbt only (blockchain SQL); no Airflow seen | **Rejected.** BSL's additional use grant bars use "for a Data or Analytics Platform"; non-production use is allowed, but a public playground and benchmark sits too close to the restriction. |
| cagov/data-infrastructure | MIT | pushed 2026-11-16; ~6 MB | Not checked; mostly infrastructure (HCL) | Permissive but probably small. Check for a dbt project and Dags. |
| dbt-labs/jaffle-shop-classic (jaffle_shop redirects here) | Apache-2.0 | archived; pushed 2024-09-12; 173 KB | dbt only | Toy project. Fine only as a worked example for annotation guidelines. |
| mattermost/mattermost-data-warehouse | unknown | GitHub API returned 404 for this name | unknown | Unavailable under that name. Drop unless found elsewhere. |
| dagster-io/dagster-open-platform | none declared | active | Dagster, not Airflow | No license means no reuse rights. Reject. |
| gonzaloremi/olist (suggested by Asmit) | none declared | last push 2021-07-16; Jupyter analysis, 0 stars | Neither. A student's Olist analysis and recommender notebooks | Reject as a corpus: no license, no dbt, no Airflow, no lineage truth. Do not use its `data/` folder as an Olist source either; get Olist from Kaggle. |

Still to vet if Asmit wants more options: SOMA-B2B-SaaS, Filecoin data portal, Flipside, and a GitHub search for repos with both `dags/` and a dbt project.

## Fallbacks if this source is dropped
- Operator mix: Apache Airflow example Dags and the provider test suites only (weaker, more demo-like; record the loss).
- T1 corpus: sqllineage tests (see `sqllineage-tests`) plus other open dbt projects (e.g. a public dbt jaffle-shop style project). Candidates not yet searched or carded.
- Real schema-change history: another public repo with long dbt history. Not yet searched.
