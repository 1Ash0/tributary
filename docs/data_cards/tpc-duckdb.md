# Data card: tpc-duckdb (TPC-H and TPC-DS via DuckDB extensions)
Status: DRAFT (M0). Terms not fully read.

- Source URL: https://duckdb.org/docs/2.0/core_extensions/tpch (TPC-H extension), https://duckdb.org/docs/1.4/core_extensions/tpcds (TPC-DS extension); full TPC-H implementation: https://github.com/duckdb/duckdb-tpch
- License / terms (quote the clause that permits this use): PENDING. Two layers to read: (1) DuckDB's license for the extensions; (2) the TPC End User License Agreement for the specifications and generators (TPC-DS v4.0.0 spec text mentions EULA version 2.2). Neither read in this pass. Do not claim any permission until read.
- Retrieved on: not generated
- Version / commit: **duckdb 2.0.1** in the core environment (ADR-002; Airflow's constraints pin 2.0.0). DuckDB 2.0 is already current, so the TPC-DS generator change (v4) noted below is in effect; do not compare generated data across 1.x and 2.x. TPC EULA text still unread: the TPC tools-download page sits behind a form where the user must tick "I have read and agree to the TPC End User License Agreement" (search result 2026-11-29), and I will not accept terms on Asmit's behalf. DuckDB's extension bundles its own generator source (the `tpch` extension folder shows `dbgen` and `tpch_extension.cpp`, with no license text visible on that page), so we never download the TPC kit. Decision: defer TPC use to M2 (when the lineage engine needs complex SQL); until then no TPC data or queries enter any result. Facts from DuckDB docs that affect the pin:
  - TPC-H databases from the `tpch` extension have small differences from the official specification (DuckDB docs warning).
  - The `tpch(query_id)` function runs fixed queries with fixed parameters.
  - The TPC-DS extension's generator will change in DuckDB 2.0 to match TPC-DS version 4 (DuckDB 1.5 docs warning). So the DuckDB version must be pinned, and output hashes will differ across that boundary.
- sha256 of raw files: PENDING. Generated data should be reproducible from (DuckDB version, scale factor, seed); record hashes of generated files at the pinned version.
- Tier: T2 per DATA.md (generated benchmark data; truth known by construction). Note: the data is synthetic, but DATA.md classes it T2 as a benchmark SQL source for the lineage engine. Revisit if this classification looks wrong; T4 is "synthetic generator-only data". Flag for Asmit.
- Schema (table, column, type, key, nullable): standard TPC-H (8 tables) and TPC-DS (24 tables) schemas; to be loaded from the extension's definitions. PENDING.
- Row counts: depend on scale factor; pick SF in ADR (SF1 database is about 250 MB per DuckDB's pregenerated list).
- Null-rate bounds: PENDING
- Known biases and gaps: synthetic uniform-ish data; not real. Useful for complex SQL shapes (nested subqueries, window functions), not for data realism.
- Allowed uses: complex SQL for the lineage engine and the SQL-lineage corpus; stress shapes.
- Forbidden uses: publishing or implying "TPC results", TPC-H/DS performance numbers, or compliance with the TPC benchmarks (DATA.md rule, and DuckDB's own docs say its results are not official TPC results).
