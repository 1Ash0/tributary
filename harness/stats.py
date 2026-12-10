"""C9 statistics (gate G28): accuracy with percentile bootstrap CIs over questions, and paired differences
between arms answering the same questions."""

from __future__ import annotations

import random
from collections.abc import Sequence

SEED, RESAMPLES = 20261211, 2000


def ci(values: Sequence[float], n: int = RESAMPLES, seed: int = SEED) -> tuple[float | None, float | None, float | None]:
    """(mean, low, high) of a 95% percentile bootstrap over the units in `values`."""
    if not values:
        return None, None, None
    rng = random.Random(seed)
    k = len(values)
    means = sorted(sum(values[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    return sum(values) / k, means[int(0.025 * n)], means[int(0.975 * n) - 1]


def paired_difference(
    a: dict[str, float], b: dict[str, float], n: int = RESAMPLES, seed: int = SEED
) -> dict[str, float | int | None]:
    """mean(a - b) over the questions both arms answered, with a paired bootstrap CI."""
    ids = sorted(set(a) & set(b))
    diffs = [a[i] - b[i] for i in ids]
    mean, lo, hi = ci(diffs, n, seed)
    return {"n": len(ids), "mean": mean, "low": lo, "high": hi}
