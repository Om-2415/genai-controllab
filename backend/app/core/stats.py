"""Small statistics helpers (no numpy dependency)."""
from __future__ import annotations

import math
from typing import Iterable, Optional


def mean(values: Iterable[float]) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def percentile(values: Iterable[float], pct: float) -> Optional[float]:
    """Linear-interpolated percentile (same method as numpy's default)."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return float(vals[0])
    rank = (pct / 100.0) * (len(vals) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return float(vals[lo])
    return vals[lo] + (vals[hi] - vals[lo]) * (rank - lo)


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[Optional[float], Optional[float]]:
    """95% Wilson score interval for a pass rate.

    Shown next to every pass rate so small datasets are not over-interpreted:
    with 20 cases, a 90% pass rate has an interval of roughly 70%-97%.
    """
    if n <= 0:
        return (None, None)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def pct_change(old: Optional[float], new: Optional[float]) -> Optional[float]:
    """Percentage change from old to new; None when not computable."""
    if old is None or new is None:
        return None
    if old == 0:
        return 0.0 if new == 0 else None
    return (new - old) / old * 100.0
