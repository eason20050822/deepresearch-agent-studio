"""按题配对的分层百分位 Bootstrap。每个重采样同时移动四组与同稿诊断对照。"""

from __future__ import annotations

import itertools
import math
import random
from collections import Counter
from statistics import median

from backend.eval.v3.data import ARMS, FAMILIES

DRAWS = 5000
SEED = 721307
METRICS = (
    "accuracy",
    "hallucination",
    "false_positive",
    "catch",
    "seen",
    "seen_before_hunt",
    "new_catch",
    "claim_precision",
    "failure",
    "coverage",
    "tokens",
    "latency_ms",
)
SHADOW_METRICS = (
    "accuracy",
    "hallucination",
    "false_positive",
    "catch",
    "claim_precision",
    "seen",
    "seen_before_hunt",
    "new_catch",
)
PAIR_NAMES = tuple(f"{b}-{a}" for a, b in itertools.combinations(ARMS, 2))
_BINARY = {"accuracy", "hallucination", "false_positive", "failure", "coverage"}


def _units(trial: dict) -> dict[str, tuple[int, int]]:
    s = trial["score"]
    return {
        "accuracy": (int(s["passed"]), 1),
        "hallucination": (int(s["hallucination"]), 1),
        "false_positive": (int(s["false_positive"]), int(s["refusal_required"])),
        "catch": (s["counter_caught"], s["counter_total"]),
        "seen": (s["counter_seen"], s["counter_total"]),
        "seen_before_hunt": (s["counter_seen_before_hunt"], s["counter_total"]),
        "new_catch": (s["counter_new_caught"], s["counter_total"]),
        "claim_precision": (s["grounded"], s["asserted"]),
        "failure": (int(trial["failed"]), 1),
        "coverage": (
            int(not trial["failed"] and trial["outcome"] in {"answered", "partial", "conflict"}),
            1,
        ),
        "tokens": (trial.get("tokens", 0), 1),
        # 先用整数微秒求和，避免不同平台累加浮点数时出现末位差异。
        "latency_ms": (round(trial.get("wall_ms", 0) * 1000), 1000),
    }


def percentile(values: list[float], p: float) -> float:
    """线性插值，位置 (n - 1)p。调用者传入非空升序样本。"""
    location = p * (len(values) - 1)
    left, right = math.floor(location), math.ceil(location)
    return values[left] + (values[right] - values[left]) * (location - left)


def wilson(hits: int, total: int) -> list[float]:
    """当样本全对或全错时同时给 Wilson 参考区间，避免把零宽自举区间误解为确定性。"""
    z = 1.959963984540054
    p = hits / total
    center = p + z * z / (2 * total)
    radius = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total)
    denom = 1 + z * z / total
    return [
        round(max(0.0, (center - radius) / denom), 8),
        round(min(1.0, (center + radius) / denom), 8),
    ]


def _interval(point: float | None, samples: list[float | None]) -> dict:
    valid = sorted(v for v in samples if v is not None)
    return {
        "estimate": round(point, 8) if point is not None else None,
        "low": round(percentile(valid, 0.025), 8) if valid and point is not None else None,
        "high": round(percentile(valid, 0.975), 8) if valid and point is not None else None,
        "valid_draws": len(valid),
    }


def draws_for(rows: list[dict]) -> list[list[int]]:
    # 按原分层大小有放回抽样，不让抽到某一类的次数决定差异。
    rng = random.Random(SEED)
    groups = [[i for i, r in enumerate(rows) if r["family"] == f] for f in FAMILIES]
    if sum(map(len, groups)) != len(rows):
        raise ValueError("未定义的抽样分层")
    return [[rng.choice(group) for group in groups for _ in group] for _ in range(DRAWS)]


def paired_counts(left: list[dict], right: list[dict]) -> dict:
    """差值为左减右。按不一致对做双侧精确 McNemar 检验。"""
    pairs = [(a["score"]["passed"], b["score"]["passed"]) for a, b in zip(left, right, strict=True)]
    won = sum(a and not b for a, b in pairs)
    lost = sum(b and not a for a, b in pairs)
    n = won + lost
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(won, lost) + 1)) / (2**n))
    return {"wins": won, "losses": lost, "ties": len(pairs) - n, "exact_p": p}


def _totals(trials: list[dict]) -> dict:
    blocks = Counter()
    for t in trials:
        blocks.update(t["block_types"])
    return {
        **{
            key: sum(t[key] for t in trials)
            for key in (
                "requests",
                "tokens",
                "prompt_tokens",
                "completion_tokens",
                "blocks",
                "retries",
                "fences",
                "format_retries",
            )
        },
        "block_types": dict(blocks),
        "median_ms": round(median(t["wall_ms"] for t in trials), 3),
        "searches": sum(len(t["searches"]) for t in trials),
        "hunter_queries": sum(s["agent"] == "Falsifier" for t in trials for s in t["searches"]),
    }


def summarize(rows: list[dict]) -> dict:
    if len(rows) != 24 or Counter(r["family"] for r in rows) != {f: 6 for f in FAMILIES}:
        raise ValueError("必须完整归档 24 道题，禁止用可用样本替代缺失任务")
    groups = {a: [r["arms"][a] for r in rows] for a in ARMS}
    # S、R 是 D 的后处理诊断，不对应额外模型调用，不记录假想成本。
    groups["S"] = [r["shadow"] for r in rows]
    groups["R"] = [r["repeat"] for r in rows]
    units = {a: [_units(t) for t in data] for a, data in groups.items()}
    draws = draws_for(rows)
    estimates = {a: {} for a in groups}
    contrasts = {
        name: {"paired": paired_counts(groups[name[0]], groups[name[2]]), "metrics": {}}
        for name in (*PAIR_NAMES, "D-S", "D-R")
    }
    for metric in METRICS:
        samples = {}
        for arm, observations in units.items():
            if arm not in ARMS and metric not in SHADOW_METRICS:
                continue
            values = [obs[metric] for obs in observations]
            num, den = map(sum, zip(*values, strict=True))
            point = num / den if den else None
            distribution = []
            for draw in draws:
                x, y = 0, 0
                for i in draw:
                    value, base = values[i]
                    x += value
                    y += base
                distribution.append(x / y if y else None)
            samples[arm] = (point, distribution)
            measure = _interval(point, distribution)
            if metric == "latency_ms":
                measure.update(total=num / 1000, count=den // 1000)
            else:
                measure.update(total=num, count=den)
            if metric in _BINARY and den:
                measure["wilson"] = wilson(num, den)
            estimates[arm][metric] = measure
        for name, result in contrasts.items():
            if name[2] not in samples:
                continue
            left, left_draws = samples[name[0]]
            right, right_draws = samples[name[2]]
            difference = left - right if left is not None and right is not None else None
            paired = [
                a - b if a is not None and b is not None else None
                for a, b in zip(left_draws, right_draws, strict=True)
            ]
            result["metrics"][metric] = _interval(difference, paired)

    # 六组真实准度对照构成一个检验族，诊断复算不混入这个族。
    largest = 0.0
    for i, name in enumerate(sorted(PAIR_NAMES, key=lambda n: contrasts[n]["paired"]["exact_p"])):
        item = contrasts[name]["paired"]
        largest = max(largest, min(1.0, item["exact_p"] * (len(PAIR_NAMES) - i)))
        item["holm_p"] = largest
    families = {}
    for f in FAMILIES:
        ids = [i for i, r in enumerate(rows) if r["family"] == f]
        summary = {}
        for a, trials in groups.items():
            hits = [int(t["score"]["passed"]) for t in trials]
            subset = [
                sum(hits[i] for i in draw if rows[i]["family"] == f) / len(ids) for draw in draws
            ]
            n = sum(hits[i] for i in ids)
            summary[a] = {
                **_interval(n / len(ids), subset),
                "total": n,
                "count": len(ids),
                "wilson": wilson(n, len(ids)),
            }
        families[f] = summary
    return {
        "bootstrap": {"draws": DRAWS, "seed": SEED, "interval": 0.95, "stratified": True},
        "arms": {a: {"metrics": estimates[a], "totals": _totals(groups[a])} for a in ARMS},
        "shadow": {"metrics": estimates["S"]},
        "repeat": {"metrics": estimates["R"]},
        "contrasts": contrasts,
        "families": families,
    }
