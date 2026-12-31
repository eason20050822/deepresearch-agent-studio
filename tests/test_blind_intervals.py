"""第二份统计核对，仅消费封存的判分和计量。不调用评测器的抽样或分位数函数。"""

import json
import math
import random
import statistics
from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "backend/eval/blind_v3"


@pytest.fixture(scope="module")
def record():
    return json.loads((DATA / "results.json").read_bytes())


def trial(row: dict, arm: str) -> dict:
    return row["arms"][arm] if arm in "ABCD" else row[{"S": "shadow", "R": "repeat"}[arm]]


def test_arm_position_and_pairwise_holm(record):
    rows = record["cases"]
    assert Counter(tuple(r["order"]) for r in rows) == Counter(permutations("ABCD"))
    pairs = record["summary"]["contrasts"]
    expected = [b + "-" + a for a, b in combinations("ABCD", 2)]
    assert set(pairs) == {*expected, "D-S", "D-R"}
    probabilities = {}
    for name, value in pairs.items():
        outcomes = Counter(
            trial(r, name[0])["score"]["passed"] - trial(r, name[2])["score"]["passed"]
            for r in rows
        )
        pair = value["paired"]
        assert (pair["wins"], pair["losses"], pair["ties"]) == (
            outcomes[1],
            outcomes[-1],
            outcomes[0],
        )
        discordant = 24 - outcomes[0]
        # 对称二项分布中离中心至少与实测一样远的全部项。含无不一致对时的退化分布。
        count = sum(
            math.comb(discordant, k)
            for k in range(discordant + 1)
            if abs(2 * k - discordant) >= abs(outcomes[1] - outcomes[-1])
        )
        exact = Fraction(count, 2**discordant)
        assert pair["exact_p"] == float(exact)
        if name in expected:
            probabilities[name] = exact
        else:
            assert "holm_p" not in pair
    for name, p in probabilities.items():
        adjusted = max(
            q * sum(v >= q for v in probabilities.values())
            for q in probabilities.values()
            if q <= p
        )
        assert pairs[name]["paired"]["holm_p"] == pytest.approx(float(min(1, adjusted)))


def sample_units(item: dict) -> dict:
    s = item["score"]
    checks = [f for f in s["facts"] if f["counter"]]
    captures = [f for f in checks if f["expressed"] and f["cited"]]
    units = {
        "accuracy": (s["passed"], 1),
        "false_positive": (s["false_positive"], s["refusal_required"]),
        "hallucination": (s["hallucination"], 1),
        "claim_precision": (s["grounded"], s["asserted"]),
        "catch": (len(captures), len(checks)),
        "new_catch": (sum(not f["seen_before_hunt"] for f in captures), len(checks)),
        "seen": (sum(f["seen"] for f in checks), len(checks)),
        "seen_before_hunt": (sum(f["seen_before_hunt"] for f in checks), len(checks)),
    }
    if "tokens" in item:
        answer = item["outcome"] in {"conflict", "answered", "partial"}
        units.update(
            coverage=(answer and not item["failed"], 1),
            failure=(item["failed"], 1),
            tokens=(item["prompt_tokens"] + item["completion_tokens"], 1),
            latency_ms=(int(round(item["wall_ms"] * 1000)), 1000),
        )
    return units


def estimate(values, indices):
    den = sum(values[i][1] for i in indices)
    return sum(values[i][0] for i in indices) / den if den else None


def assert_interval(item: dict, samples):
    valid = [x for x in samples if x is not None]
    assert len(valid) == item["valid_draws"]
    if not valid:
        assert item["estimate"] is item["low"] is item["high"] is None
        return
    cuts = statistics.quantiles(valid, n=40, method="inclusive")
    assert item["low"] == pytest.approx(cuts[0], abs=5.1e-9)
    assert item["high"] == pytest.approx(cuts[-1], abs=5.1e-9)


def test_recalculate_all_paired_intervals_from_case_records(record):
    summary = record["summary"]
    assert summary["bootstrap"] == {
        "draws": 5000,
        "seed": 721307,
        "interval": 0.95,
        "stratified": True,
    }
    rows = record["cases"]
    groups = {
        family: [i for i, r in enumerate(rows) if r["family"] == family]
        for family in ("bibliography", "update", "scope", "exception")
    }
    assert [len(ids) for ids in groups.values()] == [6] * 4
    rng = random.Random(721307)
    draws = [[g[rng.randrange(6)] for g in groups.values() for _ in range(6)] for _ in range(5000)]
    measures = {**summary["arms"], "S": summary["shadow"], "R": summary["repeat"]}
    points = {}
    samples = {}
    for arm, values in measures.items():
        units = [sample_units(trial(row, arm)) for row in rows]
        assert values["metrics"].keys() == units[0].keys()
        for metric, item in values["metrics"].items():
            observations = [u[metric] for u in units]
            point = estimate(observations, range(24))
            points[arm, metric] = point
            assert item["estimate"] == (round(point, 8) if point is not None else None)
            scale = 1000 if metric == "latency_ms" else 1
            assert item["total"] == sum(x for x, _ in observations) / scale
            assert item["count"] == sum(y for _, y in observations) / scale
            samples[arm, metric] = [estimate(observations, draw) for draw in draws]
            assert_interval(item, samples[arm, metric])
        for j, family in enumerate(groups):
            hits = [u["accuracy"][0] for u in units]
            item = summary["families"][family][arm]
            assert item["total"] == sum(hits[i] for i in groups[family])
            assert_interval(item, (sum(hits[i] for i in d[j * 6 : j * 6 + 6]) / 6 for d in draws))
    for name, pair in summary["contrasts"].items():
        for metric, item in pair["metrics"].items():
            left, right = (name[0], metric), (name[2], metric)
            a, b = points[left], points[right]
            assert item["estimate"] == (None if None in (a, b) else round(a - b, 8))
            assert_interval(
                item,
                (
                    x - y
                    for x, y in zip(samples[left], samples[right], strict=True)
                    if x is not None and y is not None
                ),
            )
