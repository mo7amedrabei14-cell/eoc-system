"""Deterministic statistical primitives.

These run in Python over an explicitly bounded set of values fetched from one
snapshot. They are used instead of dialect-specific SQL because neither engine
implements the same set: PostgreSQL has ``percentile_cont`` but no ``median``,
SQLite has neither. Computing here keeps one definition for both engines, and
every function returns ``None`` (never an approximation) when the sample cannot
support the statistic.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence


def _floats(values: Iterable[float | None]) -> list[float]:
    out: list[float] = []
    for value in values:
        if value is None:
            continue
        number = float(value)
        if math.isfinite(number):
            out.append(number)
    return out


def median(values: Sequence[float | None]) -> float | None:
    sample = sorted(_floats(values))
    if not sample:
        return None
    middle = len(sample) // 2
    if len(sample) % 2:
        return sample[middle]
    return (sample[middle - 1] + sample[middle]) / 2.0


def percentile(values: Sequence[float | None], p: float) -> float | None:
    """Linear-interpolation percentile (the R-7 / Excel ``PERCENTILE.INC`` rule)."""
    sample = sorted(_floats(values))
    if not sample:
        return None
    if p <= 0:
        return sample[0]
    if p >= 100:
        return sample[-1]
    position = (len(sample) - 1) * (p / 100.0)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sample[int(position)]
    weight = position - lower
    return sample[lower] * (1.0 - weight) + sample[upper] * weight


def variance(values: Sequence[float | None]) -> float | None:
    """Sample variance. Needs at least two observations to be defined."""
    sample = _floats(values)
    if len(sample) < 2:
        return None
    mean = sum(sample) / len(sample)
    return sum((value - mean) ** 2 for value in sample) / (len(sample) - 1)


def stdev(values: Sequence[float | None]) -> float | None:
    var = variance(values)
    return None if var is None else math.sqrt(var)


def pearson(xs: Sequence[float | None], ys: Sequence[float | None]) -> float | None:
    """Pearson correlation over complete pairs only.

    A constant series has no defined correlation, so it returns ``None`` rather
    than zero (which would be a claim about the data).
    """
    pairs = [
        (float(x), float(y))
        for x, y in zip(xs, ys)
        if x is not None and y is not None and math.isfinite(float(x)) and math.isfinite(float(y))
    ]
    if len(pairs) < 3:
        return None
    n = len(pairs)
    mean_x = sum(x for x, _ in pairs) / n
    mean_y = sum(y for _, y in pairs) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    var_x = sum((x - mean_x) ** 2 for x, _ in pairs)
    var_y = sum((y - mean_y) ** 2 for _, y in pairs)
    if var_x <= 0 or var_y <= 0:
        return None
    return cov / math.sqrt(var_x * var_y)


def iqr_bounds(values: Sequence[float | None], k: float = 1.5) -> tuple[float, float] | None:
    q1 = percentile(values, 25)
    q3 = percentile(values, 75)
    if q1 is None or q3 is None:
        return None
    spread = q3 - q1
    return (q1 - k * spread, q3 + k * spread)


def is_outlier(value: float | None, bounds: tuple[float, float] | None) -> bool:
    if value is None or bounds is None:
        return False
    low, high = bounds
    return value < low or value > high


__all__ = [
    "iqr_bounds",
    "is_outlier",
    "median",
    "pearson",
    "percentile",
    "stdev",
    "variance",
]
