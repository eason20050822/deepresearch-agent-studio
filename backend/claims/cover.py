"""精确最小原文覆盖。一个片段可以同时支持多个声明，一处争议有多条取证义务。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache
from urllib.parse import urlsplit

from backend.claims.atoms import key
from backend.models import Hit


def _independent(rows: list[Hit]) -> int:
    """保守合并同一署名或同一域名。跨站转载仍可能共享真正的数据生产者。"""
    groups: list[set[str]] = []
    for row in rows:
        host = (urlsplit(row.url).hostname or "").removeprefix("www.")
        names = {k for k in [key(row.source), host] if k} or {"unknown"}
        for group in list(groups):
            if names & group:
                names |= group
                groups.remove(group)
        groups.append(names)
    return len(groups)


def minimum_cover(needs: Mapping[str, Iterable[str]], evidence: Mapping[str, Hit]) -> dict:
    """求精确集合覆盖，并给出删除单段的敏感性和所有最优解的交集。"""
    choices = {key: frozenset(refs) for key, refs in needs.items()}
    if any(not refs or not refs.issubset(evidence) for refs in choices.values()):
        raise ValueError("不能以缺失或未观察的片段完成覆盖")
    covers: dict[str, set[str]] = {}
    for need, refs in choices.items():
        for ref in refs:
            covers.setdefault(ref, set()).add(need)

    def rank(refs: frozenset[str]) -> tuple:
        return len(refs), tuple(sorted((-evidence[ref].authority, ref) for ref in refs))

    @lru_cache(maxsize=65536)
    def solve(remaining: frozenset[str]) -> tuple[frozenset[str], frozenset[str]]:
        if not remaining:
            return frozenset(), frozenset()
        pivot = min(remaining, key=lambda k: (len(choices[k]), k))
        best: frozenset[str] | None = None
        common = frozenset()
        for ref in sorted(choices[pivot]):
            selected, core = solve(remaining - covers[ref])
            candidate = selected | {ref}
            if best is None or len(candidate) < len(best):
                common = core | {ref}
            elif len(candidate) == len(best):
                common &= core | {ref}
            if best is None or rank(candidate) < rank(best):
                best = candidate
        assert best is not None
        return best, common

    selected, core = solve(frozenset(choices))
    certificates = []
    for need, candidates in choices.items():
        found = sorted(candidates & selected)
        if not found:
            raise RuntimeError("缺少最小覆盖证书")
        sources = _independent([evidence[k] for k in sorted(candidates)])
        certificates.append(
            {
                "id": need,
                "candidates": sorted(candidates),
                "selected": found,
                "source_groups": sources,
                "fragile": sources == 1,
            }
        )
    return {
        "size": len(selected),
        "selected": sorted(selected),
        "redundant": sorted(covers.keys() - selected),
        "essential": sorted({next(iter(v)) for v in choices.values() if len(v) == 1}),
        "in_every_minimum": sorted(core),
        "fragile": [c["id"] for c in certificates if c["fragile"]],
        "obligations": certificates,
    }
