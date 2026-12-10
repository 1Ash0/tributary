# Data card: faker (synthetic PII source)
Status: COMPLETE for M1 use (2026-12-11). Version, license and hashes recorded.

- Source URL: https://github.com/joke2k/faker (PyPI package `Faker`). Not fetched this session.
- License / terms (quote the clause that permits this use): MIT. LICENSE.txt read 2026-12-11 from the installed `faker-40.63.0.dist-info/licenses/`: "Permission is hereby granted, free of charge ... to use, copy, modify", on condition the copyright and permission notice are kept. We only run it; no Faker code is copied into the repo.
- Retrieved on: installed 2026-11-29 in `.venvs/core-b`; installed version confirmed 40.63.0 on 2026-12-11
- Version / commit: **Faker 40.63.0** (requires Python >=3.10), pinned in `docs/pins/core-env.txt` per ADR-002. Faker output for a given seed can change between versions, so the version is part of DQ11 (determinism).
- sha256 of raw files: wheel `faker-40.63.0-py3-none-any.whl` 36627c20b575b4138f54b6c21f8703e9ab122fd487aca11319beec2aa6ca7232; sdist 6c5a09bfb17b3a5fa29f349a2ea86ec5af959df95ec71adc831268adfccc9d62 (PyPI JSON API, read 2026-12-11; uploaded 2026-11-20). M1 `make setup` should install with hash checking against the wheel value.
- Tier: marks columns as synthetic. The Estate that uses it stays T2 because only PII columns are synthetic and each one is flagged `pii: true, origin: synthetic` in the truth manifest (DATA.md §3.1).
- Schema (table, column, type, key, nullable): not applicable. Injected into Olist customer and seller records: names, emails, phones, street addresses (DATA.md §3.1). Exact target columns: `estate/spec/pii.yaml` (accepted with ADR-006): locale pt_BR, seed 20260101.
- Row counts: matches the Olist customer and seller tables.
- Null-rate bounds: 0% null for injected columns unless the spec says otherwise.
- Known biases and gaps: generated locale and name distributions are not those of the real Brazilian customers. Locale choice (e.g. pt_BR) is a spec decision. Generated values could accidentally match real people; they must never be treated as real or looked up.
- Allowed uses: injecting synthetic PII with a fixed seed; testing PII propagation and classification.
- Forbidden uses: mixing with real personal data; any claim the values are real.
