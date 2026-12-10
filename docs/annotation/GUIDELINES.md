# Annotation guidelines (T1) — draft, finalise in M1 before labelling

Write this file before labelling. Required sections:
1. Unit: one column-level lineage edge `source_col -> target_col` with a transformation type.
2. Transformation types and their definitions, each with two examples.
3. Edge cases with rulings: SELECT *, CTE shadowing, self-joins, CASE, COALESCE, window functions, filters (do WHERE columns create edges? ruling: yes, type `filter`, indirect), GROUP BY keys, MERGE/UPDATE, set operations.
4. Out of scope: dynamic SQL, procedural code.
5. Uncertainty: mark `uncertain: true` with a note; uncertain items are excluded from F1 and counted separately.
