"""冻结的同稿对照。只在模型退出后重算，不能在推理时影响任何一个分支。"""

from __future__ import annotations

from collections import Counter

from backend.claims.atoms import Atom, Intent, Reading
from backend.claims.falsifier import Hunt
from backend.claims.graph import reconcile
from backend.rag import HybridIndex


def diagnostic(trial: dict, question: str, index: HybridIndex, *, repeat: bool) -> dict:
    graph = trial["graph"]
    if not graph:
        if not trial["failed"]:
            raise ValueError("完整流程缺少图谱")
        return {"failed": True, "outcome": "failed", "report": "", "refs": [], "searches": []}
    initial_searches = [s for s in trial["searches"] if s["agent"] != "Falsifier"]
    observed = {ref for event in initial_searches if event["ok"] for ref in event["hits"]}
    if set(graph["initial_order"]) != observed:
        raise ValueError("原观察池与研究者的真实回包不一致")
    candidates = {chunk.chunk_id: chunk for chunk in index.chunks}
    seeds = [
        Reading(Atom(**s["atom"]), s["quote"], s["ref"])
        for s in graph["drafts"][: graph["seed_count"]]
    ]
    hunt = Hunt(Intent.read(question), {k: candidates[k] for k in graph["initial_order"]}, seeds)
    sent = Counter(
        (s["query"], s["mode"], s["top_k"], tuple(s["hits"]))
        for s in trial["searches"]
        if s["agent"] == "Falsifier"
    )
    planned = Counter(
        (q["query"], q["mode"], q["top_k"], tuple(q["hits"])) for q in graph["queries"]
    )
    if sent != planned:
        raise ValueError("猎手计划与实际执行不一致")
    searches = initial_searches.copy()
    if repeat:
        for plan in graph["queries"]:
            hits = index.search(question, plan["top_k"], plan["mode"])
            for hit in hits:
                hunt.found.setdefault(hit.chunk_id, hit)
            searches.append(
                {
                    "query": question,
                    "agent": "Repeat",
                    "ok": True,
                    "mode": plan["mode"],
                    "top_k": plan["top_k"],
                    "hits": [h.chunk_id for h in hits],
                }
            )
    refs = dict(enumerate(graph["draft_refs"], 1))
    alt = reconcile(hunt, graph["draft"], refs, visible_only=not repeat)
    return {
        "failed": trial["failed"],
        "outcome": alt.outcome,
        "report": alt.report,
        "refs": [c.chunk_id for c in alt.citations],
        "searches": searches,
    }
