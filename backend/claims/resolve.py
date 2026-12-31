"""在同一主体和指标内核对期间、口径、单位及取值。没有时间穿越或多数表决。"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Literal

from backend.claims.atoms import Atom, Intent, Reading, key

Relation = Literal["SUPPORTS", "CONTRADICTS", "SCOPE_MISMATCH", "OUTDATED"]
Verdict = Literal["VERIFIED", "CONTESTED", "SCOPE_LIMITED", "INSUFFICIENT"]


def _time(period: str) -> tuple[int, int]:
    """只在相同粒度内排序。月份、季度和全年不做等值比较。"""
    value = key(period)
    if match := re.fullmatch(r"(\d{4})年(?:度)?", value):
        return int(match[1]), 0
    if match := re.fullmatch(r"(\d{4})年(\d{1,2})月", value):
        return int(match[1]), int(match[2])
    if match := re.fullmatch(r"(\d{4})年第([一二三四1-4])季度", value):
        return int(match[1]), "一二三四".find(match[2]) + 1 or int(match[2])
    if match := re.fullmatch(r"(\d{4})年([上下])半年", value):
        return int(match[1]), 1 if match[2] == "上" else 2
    return (0, 0)


def _grain(period: str) -> str:
    for suffix in ("月", "季度", "半年", "年度"):
        if period.endswith(suffix):
            return suffix
    return "年" if _time(period)[0] else "未注明"


def relation(claim: Atom, source: Atom) -> Relation | None:
    if claim.group != source.group:
        return None
    if _grain(claim.period) != _grain(source.period):
        return "SCOPE_MISMATCH"
    if _time(claim.period) != _time(source.period):
        return "OUTDATED" if _time(source.period) < _time(claim.period) else "SCOPE_MISMATCH"
    if key(claim.scope) != key(source.scope) or claim.unit != source.unit:
        return "SCOPE_MISMATCH"
    if claim.identity[-1] == source.identity[-1]:
        return "SUPPORTS"
    return "CONTRADICTS"


@dataclass(frozen=True)
class Decision:
    atom: Atom
    label: Verdict
    reason: str


def _failure(target: Atom, reason: str) -> list[Decision]:
    return [Decision(target, "INSUFFICIENT", reason)]


def resolve(
    intent: Intent,
    proposals: list[Atom],
    readings: list[Reading],
    *,
    incomplete: bool = False,
) -> list[Decision]:
    """一个指标可以产生多条结论。分歧的两边都生成独立的取证义务。"""
    first = proposals[0]
    if any(a.group != first.group for a in proposals):
        raise ValueError("不同主体或指标不能在同一组里求解")
    if incomplete:
        return _failure(first, "反证查询没有全部完成，暂不确认。")
    pool = [r.atom for r in readings if r.atom.group == first.group]
    if first.book:
        # 书目是连接键。问题中限定的测量年份、分母不能套在论文编号上。
        when, scope = first.period, first.scope
    else:
        when, scope = intent.period, intent.scope
    if scope:
        pool = [a for a in pool if key(a.scope) == key(scope)]
    target = replace(first, scope=scope or first.scope, period=when or first.period)
    if not pool:
        return _failure(target, "没有找到与请求范围相同的原句，不能借用其他分母。")
    if not first.book and intent.latest:
        grain = _grain(intent.cutoff or first.period)
        pool = [a for a in pool if _grain(a.period) == grain]
        if intent.cutoff:
            pool = [a for a in pool if _time(a.period) <= _time(intent.cutoff)]
        if not pool:
            return _failure(
                replace(target, period=intent.cutoff or first.period), "截止期内没有同粒度的观测。"
            )
        when = max((a.period for a in pool), key=_time)
    if when:
        pool = [
            a for a in pool if (_time(a.period) == _time(when) and _grain(a.period) == _grain(when))
        ]
    else:
        # 未要求“最新”时，不能仅凭新记录推翻历史事实。
        periods = {(_time(a.period), _grain(a.period)) for a in proposals}
        pool = [a for a in pool if (_time(a.period), _grain(a.period)) in periods]
    if not pool:
        return _failure(target, "缺少所问观测期的同口径记录，不能借用相邻年份。")

    # 同时匹配已起草的主体与指标。新片段不能给报告平添未提过的其他指标。
    cells: dict[tuple, list[Atom]] = defaultdict(list)
    for atom in pool:
        cell = (key(atom.scope), atom.unit, _grain(atom.period), _time(atom.period))
        if not any(relation(old, atom) == "SUPPORTS" for old in cells[cell]):
            cells[cell].append(atom)
    revised = any(not any(relation(a, b) == "SUPPORTS" for b in pool) for a in proposals)
    multiple = len(cells) > 1
    result = []
    for bucket in cells.values():
        for candidate in bucket:
            if len(bucket) > 1:
                result.append(
                    Decision(
                        candidate,
                        "CONTESTED",
                        "同一主体、期间、口径与单位有不同记录。保留各值，不取平均。",
                    )
                )
            elif not candidate.book and (multiple or intent.universal or revised):
                if revised and intent.latest:
                    reason = "已收窄到能核实的最新观测期，旧记录只保留在审校轨迹。"
                elif revised and when:
                    reason = "已按题目限定的期间和口径重新选择原句。"
                elif intent.universal:
                    reason = "样本或分组记录不能外推到全部情况，例外需单独列出。"
                else:
                    reason = "不同范围、期间或单位只能分别陈述，不能拼成同一指标。"
                result.append(Decision(candidate, "SCOPE_LIMITED", reason))
            else:
                result.append(Decision(candidate, "VERIFIED", "在已查资料中找到同口径支持。"))
    return result
