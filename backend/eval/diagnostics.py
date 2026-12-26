"""两个独立诊断。原题检索不经过规划，关闭补查的成对实验保留所有其他节点。"""

from statistics import fmean

from backend.rag import HybridIndex

MODES = ("bm25", "vector", "rrf", "hybrid")
CUTOFFS = (1, 3, 5)


def retrieval(index: HybridIndex, cases: list[dict]) -> dict:
    """逐题对标注段落去重。一条证据可以支撑多条事实，不能因此重复计算召回。"""
    references = []
    for case in cases:
        targets = {(item["doc_id"], item["paragraph"]) for item in case["facts"]}
        if targets:
            references.append((case, targets))

    count = sum(len(targets) for _, targets in references)
    summary = []
    for mode in MODES:
        counts = {str(k): 0 for k in CUTOFFS}
        misses = []
        for case, targets in references:
            hits = index.search(case["question"], top_k=max(CUTOFFS), mode=mode)
            for k in CUTOFFS:
                found = {(h.doc_id, h.paragraph) for h in hits[:k]}
                counts[str(k)] += len(targets & found)
            missed = targets - {(h.doc_id, h.paragraph) for h in hits}
            if missed:
                misses.append(
                    {
                        "id": case["id"],
                        "missing": [f"{doc}:p{paragraph}" for doc, paragraph in sorted(missed)],
                        "returned": [h.chunk_id for h in hits],
                    }
                )
        summary.append({"mode": mode, "hits": counts, "misses": misses})
    return {"questions": len(references), "targets": count, "ranking": summary}


def refinement(default: list[dict], disabled: list[dict]) -> dict:
    """以题号配对，报告净增之外的双向变化，避免用平均数掩盖退化。"""
    if [c["id"] for c in default] != [c["id"] for c in disabled]:
        raise ValueError("消融对照必须按相同题号逐题配对")

    def stats(rows: list[dict]) -> dict:
        return {
            "passed": sum(row["passed"] for row in rows),
            "tokens": round(fmean(row["tokens"] for row in rows), 1),
            "tools": sum(row["tool_calls"] for row in rows),
        }

    gained, lost = [], []
    for full, off in zip(default, disabled, strict=True):
        if full["passed"] != off["passed"]:
            (gained if full["passed"] else lost).append(full["id"])
    return {
        "total": len(default),
        "default": stats(default),
        "disabled": stats(disabled),
        "gained": gained,
        "lost": lost,
        "cases": [
            {
                key: row[key]
                for key in ("id", "outcome", "passed", "tokens", "tool_calls", "sources")
            }
            for row in disabled
        ],
    }
