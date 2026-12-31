"""用真实列举的小样本核对频数合并。没有重新推理或变更冻结计分。"""

import json
import statistics
from collections import Counter
from fractions import Fraction
from itertools import product
from math import prod

import pytest

from scripts.audit_bootstrap import NOTE, RESULTS, Band, audit, exact_band, quantile, render


def test_interpolation_across_large_plateau_keeps_exact_rank():
    # 共 40m 个值，前 m 个为 0。第 2.5 百分位在 m−1 与 m 之间，插值权重为 39/40。
    m = 10**20
    counts = Counter({Fraction(0): m, Fraction(1): 39 * m})
    assert quantile(counts, Fraction(1, 40)) == Fraction(39, 40)
    assert quantile(counts, Fraction(39, 40)) == 1


@pytest.mark.parametrize(
    "groups",
    [
        [[(1, 1, 0, 1), (0, 1, 1, 1)]],
        [[(0, 1, 0, 1), (1, 1, 1, 1), (1, 1, 1, 1)]],
        [
            [(1, 2, 2, 3), (0, 0, 0, 1), (0, 0, 0, 1)],
            [(1, 1, 0, 0), (0, 0, 0, 0)],
        ],
        [
            [(2, 3, 1, 2), (0, 5, 1, 4), (0, 0, 0, 0), (3, 3, 3, 4)],
            [(0, 0, 0, 0), (1, 1, 0, 1)],
        ],
    ],
)
def test_weighted_quantiles_equal_expanded_ordered_draws(groups):
    # 不复用频数法。每个位置展开所有备选项，重复项占独立位置。
    slots = [layer for layer in groups for _ in layer]
    values = []
    for draw in product(*slots):
        a, b, c, d = map(sum, zip(*draw, strict=True))
        if b and d:
            values.append(Fraction(a, b) - Fraction(c, d))
    percentiles = statistics.quantiles(values, n=40, method="inclusive")
    exact = Band(percentiles[0], percentiles[-1], len(values), prod(map(len, slots)))
    assert exact_band(groups) == exact
    assert exact_band([layer[::-1] for layer in reversed(groups)]) == exact


def test_missing_denominator_is_not_zero():
    with pytest.raises(ValueError, match="分母"):
        exact_band([[(0, 0, 1, 1)]])
    with pytest.raises(ValueError, match="分层"):
        exact_band([[]])


def test_audit_covers_all_discrete_bands_and_preserves_the_frozen_draws():
    original = RESULTS.read_bytes()
    data = json.loads(original)
    entries = list(audit(data))
    by_id = {(i.target, i.metric): i for i in entries}
    assert len(by_id) == len(entries) == 156
    assert len([i for i in entries if i.metric == "accuracy"]) == 38
    assert data["summary"]["bootstrap"]["draws"] == 5000
    # 这些有效率能从真实分层内的非空题数直接算出。
    for entry in entries:
        rows = entry.exact
        assert rows.total == (6**6 if "/" in entry.target else 6**24)
        expected = Fraction(1)
        if entry.metric == "false_positive":
            expected -= Fraction(3, 6) ** 6
        if entry.metric == "claim_precision" and "A" in entry.target:
            expected -= Fraction(5, 6) ** 6
        assert Fraction(rows.valid, rows.total) == expected
    assert NOTE.read_text(encoding="utf-8") == render(entries)
    assert RESULTS.read_bytes() == original
