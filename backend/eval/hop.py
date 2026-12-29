"""挑战集的只读装载、无泄漏检查与证据判分。金标不传给状态机。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import TypeAdapter

from backend.eval.metrics import _body, _compact, _matched, score_case
from backend.models import Document, Run
from backend.rag import HybridIndex

HERE = Path(__file__).resolve().parent
MODES = ("bm25", "vector", "rrf", "hybrid")


def load_challenge() -> tuple[list[dict], HybridIndex, dict]:
    data, corpus = (
        (HERE / name).read_bytes().replace(b"\r\n", b"\n")
        for name in ("hop_challenge.json", "hop_corpus.json")
    )
    cases = json.loads(data)
    if [c["id"] for c in cases] != [f"H{i:02}" for i in range(1, 13)]:
        raise ValueError("挑战集必须包含 H01 至 H12")
    docs = TypeAdapter(list[Document]).validate_json(corpus)
    return (
        cases,
        HybridIndex(docs),
        {
            "challenge_sha256": hashlib.sha256(data).hexdigest(),
            "corpus_sha256": hashlib.sha256(corpus).hexdigest(),
        },
    )


def audit_question(case: dict, index: HybridIndex) -> dict:
    """取到所有正分候选。只要能用原题搜到目标段，即使排在末位也判泄漏。"""
    link, result = case["facts"]
    question = case["question"]
    (anchor,) = link["terms"]
    by_doc = {d.id: d for d in index.documents}
    source, target = (by_doc[f["doc_id"]] for f in (link, result))
    if source.id == target.id or any(d.synthetic for d in index.documents):
        raise ValueError("必须使用两份独立来源，禁止通过 synthetic 隐藏文档")
    if anchor in question or _matched(_compact(question), result):
        raise ValueError(f"{case['id']} 题面泄漏")
    if [h.doc_id for h in index.chunks if _matched(_compact(h.text), result)] != [target.id]:
        raise ValueError(f"{case['id']} 定量事实应唯一定位到目标段")
    if anchor not in source.paragraphs[0] or anchor not in target.paragraphs[0]:
        raise ValueError(f"{case['id']} 书目与摘要未通过正文连接")
    routes = {}
    for mode in MODES:
        hits = [h.doc_id for h in index.search(question, len(index.chunks), mode)]
        followup = [h.doc_id for h in index.search(anchor, 5, mode)]
        if target.id in hits or source.id not in hits[:5] or target.id not in followup:
            raise ValueError(f"{case['id']} {mode} 首轮泄漏或无法补查")
        routes[mode] = {
            "candidates": len(hits),
            "source_rank": hits.index(source.id) + 1,
            "target_rank": None,
            "followup_rank": followup.index(target.id) + 1,
        }
    return {
        "anchor": anchor,
        "routes": routes,
        "sources": [
            {"doc_id": d.id, "source": d.source, "text": d.paragraphs[0], "url": d.url}
            for d in (source, target)
        ],
    }


def trace_evidence(events: list[dict]) -> dict:
    """来自工具的实际查询与命中。仅在每轮内部排序，消除并发回包先后的差异。"""
    searches, reviews, refinements = [], [], []
    for event in events:
        data, kind = event["data"], event["kind"]
        if kind == "refine":
            refinements.append(data["queries"])
        if kind == "review":
            reviews.append(
                {
                    "passed": data["passed"],
                    "accepted": [c["chunk_id"] for c in data["accepted"]],
                    "feedback": data["feedback"],
                }
            )
        if kind != "span_end" or data["kind"] != "tool":
            continue
        if data["name"] not in {"hybrid_kb_search", "web_search_mock_or_live"}:
            continue
        args = data["inputs"]
        searches.append(
            {
                "round": len(refinements),
                "query": args["query"],
                "mode": args.get("mode", "bm25"),
                "hits": [hit["chunk_id"] for hit in (data["output"] or {}).get("hits", [])],
            }
        )
    searches.sort(key=lambda q: (q["round"], q["query"], q["mode"]))
    return {"searches": searches, "reviews": reviews, "refinements": refinements}


def score_chain(case: dict, run: Run, events: list[dict], index: HybridIndex) -> dict:
    """在原判分上要求两条事实分别有正文角标。判分不读取策略、轮数或 Refine 状态。"""
    score = score_case(case, run, events, index)
    lines = _body(run)
    supported = all(
        any(
            c.doc_id == fact["doc_id"]
            and c.paragraph == fact["paragraph"]
            and _matched(_compact(c.text), fact)
            and any(f"[{c.number}]" in line and _matched(_compact(line), fact) for line in lines)
            for c in run.citations
        )
        for fact in case["facts"]
    )
    if score["passed"] and not supported:
        score.update(passed=False, category="缺少双源引用", reason="正文缺少书目或结果的独立引用。")
    return score
