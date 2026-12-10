"""Draw the T1 annotation sample: seeded random choice of small dbt models from the pinned corpus clone.

    python -m tools.t1_sample    # prints commit and paths; written to docs/annotation/SAMPLE.md by hand-off

Pointer-only (ADR-008): prints paths and line counts, never code.
"""

from __future__ import annotations

import random
import subprocess
import sys
from pathlib import Path

from tools.config import ROOT

CORPUS = ROOT / "raw" / "corpus" / "cal-itp-data-infra"
SEED, SIZE, MIN_LINES, MAX_LINES = 20261211, 10, 8, 45


def line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8", errors="replace").splitlines())


def main() -> int:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=CORPUS, capture_output=True, text=True, check=True
    ).stdout.strip()
    files = sorted(p.relative_to(CORPUS).as_posix() for p in CORPUS.rglob("*.sql") if "/models/" in p.as_posix())
    small = [
        f
        for f in files
        if MIN_LINES <= len((CORPUS / f).read_text(encoding="utf-8", errors="replace").splitlines()) <= MAX_LINES
    ]
    sample = sorted(random.Random(SEED).sample(small, SIZE))
    print(f"commit {commit}\nmodels {len(files)} eligible {len(small)} seed {SEED}")
    for f in sample:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
