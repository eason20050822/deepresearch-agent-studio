"""冻结后复核离散指标的抽样误差。只读已封存计分，不调用模型、判分器或重抽样实现。"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "backend/eval/blind_v3/results.json"
NOTE = ROOT / "docs/BOOTSTRAP_AUDIT.md"
NAMES = {
    "accuracy": "任务准确率",
    "hallucination": "幻觉风险率",
    "false_positive": "拒答假阳性率",
    "catch": "反证捕获率",
    "new_catch": "原观察外新捕获",
    "seen_before_hunt": "原观察反证可见率",
    "seen": "最终观察反证可见率",
    "claim_precision": "声明有据率",
    "failure": "流程失败率",
    "coverage": "回答覆盖率",
}
# 一道题的两组分子与分母。单组时右边恒为 0/1。
Unit = tuple[int, int, int, int]


@dataclass(frozen=True)
class Band:
    low: Fraction
    high: Fraction
    valid: int
    total: int


def quantile(counts: Counter[Fraction], p: Fraction) -> Fraction:
    """有序频数表的第 (n−1)p 位，跨两个值时按位置线性插值。"""
    position = (sum(counts.values()) - 1) * p
    left, remainder = divmod(position.numerator, position.denominator)
    right = left + bool(remainder)
    offset = 0
    for value, weight in sorted(counts.items()):
        offset += weight
        if left < offset:
            first = value
            break
    else:
        raise ValueError("没有有效分母")
    if right < offset:
        return first
    second = min(v for v in counts if v > first)
    return first + (second - first) * Fraction(remainder, position.denominator)


def exact_band(groups: Iterable[Sequence[Unit]]) -> Band:
    """同题同抽。每一步合并相同的充分统计量，权重为到达该状态的有序序列数。"""
    totals = Counter({(0, 0, 0, 0): 1})
    expected = 1
    for group in groups:
        if not group:
            raise ValueError("分层不能为空")
        n = len(group)
        expected *= n**n
        choices = Counter(group)
        for _ in range(n):
            step: Counter[Unit] = Counter()
            for (a, b, c, d), weight in totals.items():
                for (x, y, u, v), copies in choices.items():
                    step[a + x, b + y, c + u, d + v] += weight * copies
            totals = step
    if sum(totals.values()) != expected:
        raise ValueError("有序样本计数不守恒")
    counts: Counter[Fraction] = Counter()
    for (a, b, c, d), weight in totals.items():
        if b and d:
            counts[Fraction(a, b) - Fraction(c, d)] += weight
    return Band(
        quantile(counts, Fraction(1, 40)),
        quantile(counts, Fraction(39, 40)),
        sum(counts.values()),
        expected,
    )


def reading(row: dict, arm: str, metric: str) -> tuple[int, int]:
    if not arm:
        return 0, 1
    trial = row["arms"][arm] if arm in row["arms"] else row[{"S": "shadow", "R": "repeat"}[arm]]
    s = trial["score"]
    if metric == "coverage":
        answer = trial["outcome"] in ("answered", "partial", "conflict") and not trial["failed"]
        return int(answer), 1
    if metric == "failure":
        return int(trial["failed"]), 1
    return {
        "accuracy": (int(s["passed"]), 1),
        "false_positive": (int(s["false_positive"]), int(s["refusal_required"])),
        "hallucination": (int(s["hallucination"]), 1),
        "claim_precision": (s["grounded"], s["asserted"]),
        "catch": (s["counter_caught"], s["counter_total"]),
        "new_catch": (s["counter_new_caught"], s["counter_total"]),
        "seen": (s["counter_seen"], s["counter_total"]),
        "seen_before_hunt": (s["counter_seen_before_hunt"], s["counter_total"]),
    }[metric]


@dataclass(frozen=True)
class Audit:
    target: str
    metric: str
    recorded: dict
    exact: Band

    @property
    def changed(self) -> bool:
        # 归档端点以小数点后八位发布。
        return any(
            round(float(v), 8) != self.recorded[k]
            for k, v in (("low", self.exact.low), ("high", self.exact.high))
        )


def audit(data: dict) -> Iterable[Audit]:
    summary = data["summary"]
    families = {
        key: [r for r in data["cases"] if r["family"] == key] for key in summary["families"]
    }
    if (
        len(data["cases"]) != 24
        or len(families) != 4
        or any(len(rows) != 6 for rows in families.values())
    ):
        raise ValueError("需要四个各六题的分层")
    tables = {
        **summary["arms"],
        "S": summary["shadow"],
        "R": summary["repeat"],
        **summary["contrasts"],
    }
    for name, table in tables.items():
        left, _, right = name.partition("-")
        for metric, recorded in table["metrics"].items():
            if metric in ("tokens", "latency_ms"):
                continue
            groups = [
                [(*reading(r, left, metric), *reading(r, right, metric)) for r in rows]
                for rows in families.values()
            ]
            yield Audit(name, metric, recorded, exact_band(groups))
    # 每个单独类别的分数只与本层六次抽取有关，其他三层的权重可同时约掉。
    for key, values in summary["families"].items():
        for arm, recorded in values.items():
            units = [(*reading(r, arm, "accuracy"), 0, 1) for r in families[key]]
            yield Audit(f"{key}/{arm}", "accuracy", recorded, exact_band([units]))


def span(low: float | Fraction, high: float | Fraction) -> str:
    return f"[{100 * float(low):.2f}, {100 * float(high):.2f}]"


def table(items: Sequence[Audit]) -> str:
    rows = [
        "| 组别或差值 | 指标 | 原 5,000 次 | 完整分布 | 有效抽样 | 有效权重 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in items:
        r, e = item.recorded, item.exact
        rows.append(
            f"| {item.target} | {NAMES[item.metric]} | {span(r['low'], r['high'])} "
            f"| {span(e.low, e.high)} | {r['valid_draws']:,} | {e.valid / e.total:.4%} |"
        )
    return "\n".join(rows)


def render(items: Sequence[Audit]) -> str:
    changes = [i for i in items if i.changed]
    accuracy = [i for i in items if i.metric == "accuracy"]
    return f"""# 只抽 5,000 次，区间端点会差多少？

[主报告](BLIND_V3_REPORT.md) · [冻结方案](V3_PROTOCOL.md) · [分数与计量](../backend/eval/blind_v3/results.json) · [核对程序](../scripts/audit_bootstrap.py)

这是**事后检查**。主表继续使用预注册的 5,000 次分层配对 Bootstrap。这里固定 24 道题及其分数，计算每一种重抽样结果出现的次数。看的是随机抽样给区间端点带来的波动，不增加题数，不另选随机种子。

- 共核对 {len(items)} 个 95% 区间，其中 {len(items) - len(changes)} 个与完整重抽样分布的端点一致，按原档小数点后八位比较。
- 准确率区间有 **{sum(not i.changed for i in accuracy)}/{len(accuracy)}** 个一致，涵盖 6 个组别、8 个配对差值、4 类题各 6 个组别。A 至 D 是四组实测，S 和 R 是同稿复算。
- 只复核以整数计数为分子和分母的比例。Token 和墙钟的 5,000 次区间由[另一份测试](../tests/test_blind_intervals.py)独立复算，未在这里求完整分布。

## 所有出现差异的行

单组区间以百分数表示。配对差值按左组减右组计算，单位为百分点。最后两列分别是原抽样中分母有效的次数，以及所有可能抽样中分母有效的比例。

{table(changes)}

以 D−C 为例，反证捕获率差的上端对恰好抽中哪些题比较敏感。同一道题的多条反证一起进入或离开样本，分母也跟着变。完整分布能消除这次有限抽样引入的波动，无法修复题量小、材料来源单一或选题偏差。主要结论仍按四个实测组之间六次配对比较的精确 McNemar 检验与 Holm 校正判定。

## 怎样在不生成海量样本的情况下复核

1. 每类题有放回地抽六次，四类共有 `6^24` 种等概率的有序抽法，约 4.74 × 10¹⁸ 种。只看某一类时，另三类的权重可同时约去，剩 `6^6` 种。
2. 每次抽中一题，同时累加两组各自的分子和分母。四个累计值相同的路径合并，保留它们的条数。按层逐次推进，检查总权重。两边用的是同一串题号。
3. 最后才做除法。任一必需分母为零就不产生比率。其余结果以有理数精确排序，按出现次数加权，在 `(n−1)p` 处线性插值，`p` 取 2.5% 和 97.5%。
4. 只有三道应拒答题，都在同一层。六次全避开这三题的概率为 `(3/6)^6`。A 组只在一道题上有计入声明有据率的断言，六次没抽到它的概率为 `(5/6)^6`。零分母与真实的 0% 要分开看。

用 `python -m scripts.audit_bootstrap --check` 可离线核对本页。小型样本还会[逐项列举抽法](../tests/test_bootstrap_audit.py)，检验频数合并、分母和插值。

<details>
<summary>展开全部 {len(items)} 个区间</summary>

`bibliography` 为追溯书目，`update` 为年份更新，`scope` 为口径与分母，`exception` 为反例与拒答。

{table(items)}

</details>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="只读复算并核对文档")
    action.add_argument("--write", action="store_true", help="仅写出 BOOTSTRAP_AUDIT.md")
    args = parser.parse_args()
    items = list(audit(json.loads(RESULTS.read_bytes())))
    note = render(items)
    if args.write:
        NOTE.write_text(note, encoding="utf-8", newline="\n")
    elif NOTE.read_text(encoding="utf-8") != note:
        raise SystemExit("重抽样核对表与归档不一致")
    print(f"{len(items)} 个比例区间，有限抽样与完整分布的端点差异如下")
    print(table([i for i in items if i.changed]))


if __name__ == "__main__":
    main()
