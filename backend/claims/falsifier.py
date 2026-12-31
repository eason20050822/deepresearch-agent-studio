"""在 Critic 最后一次核查后、Writer 组稿前运行的一轮宿主反证检索。"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from backend.claims.atoms import Atom, Intent, Reading, atomize
from backend.core.critic import is_grounded
from backend.core.session import Session
from backend.models import Hit, Review

# 三个查询有不同的核查方向。都只走本地工具，永不让模型复述查询或决定目标文档。
LIMIT = 24
TOP_K = 8


def queries(atom: Atom, intent: Intent) -> dict[str, str]:
    focus = f"{atom.subject} {atom.metric}"
    if atom.book:
        focus = f"{focus} arXiv {atom.value}"
    period = intent.cutoff or intent.period
    if not period and atom.period[:4].isdigit():
        period = f"{int(atom.period[:4]) + 1}年"
    return {
        "opposite": f"{focus} {atom.period} {atom.scope} 反例 不成立 不支持 更正 争议",
        "latest": f"{focus} {period} 最新 年度 修订 更新 实际",
        "exception": f"{focus} {intent.scope or atom.scope} 例外 除外 分母 限制 条件",
    }


@dataclass
class Hunt:
    intent: Intent
    # 记录探查前的观察池，供纯宿主对照使用。新材料不写入模型的提示窗口。
    initial: dict[str, Hit]
    seeds: list[Reading]
    found: dict[str, Hit] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)
    incomplete: set[tuple[str, str]] = field(default_factory=set)

    def draft_id(self, atom: Atom) -> str:
        for i, seed in enumerate(self.seeds, 1):
            if atom.identity == seed.atom.identity:
                return f"d{i}"
        return ""


def draft_sentences(session: Session, review: Review) -> list[Reading]:
    """只从通过引用校验的提名片段起草。缺口、问题或整个索引都不能充当事实。"""
    draft = []
    for claim in review.accepted:
        hit = session.evidence.get(claim.chunk_id)
        if is_grounded(claim, hit):
            draft.extend(atomize(claim.text, claim.chunk_id))
    for note in review.feedback:
        if note.issue != "conflict":
            continue
        for ref in note.chunk_ids:
            if hit := session.evidence.get(ref):
                draft.extend(atomize(hit.text, ref))
    return draft


class Falsifier:
    """所有探查词先生成再执行，禁止从前一条探查结果递归生成额外查询。"""

    async def examine(self, session: Session, drafts: list[Reading]) -> Hunt:
        unique: dict[tuple, Reading] = {}
        for row in drafts:
            unique.setdefault(row.atom.identity, row)
        if len(unique) > LIMIT:
            raise ValueError(f"原子声明超过每次 {LIMIT} 条的反证预算")
        hunt = Hunt(
            Intent.read(session.run.question), dict(session.evidence), list(unique.values())
        )
        agenda: dict[tuple[str, str], list[int]] = defaultdict(list)
        for i, seed in enumerate(hunt.seeds):
            for kind, query in queries(seed.atom, hunt.intent).items():
                agenda[kind, query.strip()].append(i)
        with session.trace.span(
            "强制反证检索", "Falsifier", {"claims": len(unique), "rounds": 1}
        ) as span:
            for (kind, query), owners in agenda.items():
                args = {"query": query, "top_k": TOP_K, "mode": "hybrid"}
                result = await session.tools.call("hybrid_kb_search", args, agent="Falsifier")
                hits = (
                    [Hit.model_validate(h) for h in result.data.get("hits", [])]
                    if result.ok
                    else []
                )
                if not result.ok or result.degraded:
                    hunt.incomplete.update(hunt.seeds[i].atom.group for i in owners)
                for hit in hits:
                    hunt.found.setdefault(hit.chunk_id, hit)
                entry = {
                    "drafts": [f"d{i + 1}" for i in owners],
                    "direction": kind,
                    **args,
                    "hits": [h.chunk_id for h in hits],
                    "new": [h.chunk_id for h in hits if h.chunk_id not in hunt.initial],
                    "ok": result.ok,
                    "degraded": result.degraded,
                }
                hunt.log.append(entry)
                session.trace.emit("challenge", **entry)
            span.finish(
                output={
                    "queries": len(hunt.log),
                    "distinct_new": len(hunt.found.keys() - hunt.initial.keys()),
                },
                status="review" if hunt.incomplete else "ok",
            )
        return hunt
