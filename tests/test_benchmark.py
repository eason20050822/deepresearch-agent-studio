"""协议与计量回归。不把一次运行的最高分硬编码成通过条件。"""

import json
from collections import Counter

from backend.core.engine import ResearchEngine
from backend.eval.metrics import _matched
from backend.eval.run_benchmark import evaluate, inputs, summarize
from backend.eval.strategies import execute_strategy
from backend.rag import HybridIndex
from backend.storage import Repository


def test_dataset_is_traceable_and_balanced():
    cases, _, _ = inputs()
    docs = {d.id: d for d in HybridIndex().documents}
    assert Counter(c["topic"] for c in cases) == {
        "rag": 6,
        "chips": 6,
        "ev": 6,
        "agents": 6,
        "quantum": 6,
    }
    for case in cases:
        if case["tier"] == "multi":
            assert len({f["doc_id"] for f in case["facts"]}) >= 2
        for fact in case["facts"]:
            text = docs[fact["doc_id"]].paragraphs[fact["paragraph"] - 1]
            assert _matched("".join(text.casefold().split()), fact), fact["label"]


async def test_direct_has_no_opportunity_and_no_trace_of_tools():
    store = Repository(":memory:")
    try:
        engine = ResearchEngine(store)
        run = await execute_strategy(engine, "direct", "RRF 怎么合并多个结果？", 3)
        spans = [e["data"] for e in store.events(run.trace_id) if e["kind"] == "span_end"]
        assert not any(s["kind"] == "tool" for s in spans)
        assert sum(s["kind"] == "llm" for s in spans) == 1
        assert not run.citations
        result = await evaluate(engine.index, "direct", inputs()[0][0])
        summary = summarize([result])
        assert summary["recovery"] is None and summary["citation"] is None
    finally:
        store.close()


async def test_references_are_not_passed_to_agent():
    case = inputs()[0][0]
    index = HybridIndex()
    actual = await evaluate(index, "multi", case)
    # 只换标签，同一输入必须生成相同报告、不同判分。
    wrong = {**case, "facts": [{"label": "测试哨兵", "terms": ["never_visible_83641"]}]}
    altered = await evaluate(index, "multi", wrong)
    assert actual["report"] == altered["report"]
    assert altered["missed"] == ["测试哨兵"]
    assert "never_visible_83641" not in actual["report"]


def test_release_bundle_agrees_with_inputs():
    from backend.eval.run_benchmark import HERE, ROOT

    cases, data_hash, corpus_hash = inputs()
    results = json.loads((HERE / "results.json").read_bytes())
    assert results["dataset_sha256"] == data_hash
    assert results["corpus_sha256"] == corpus_hash
    shipped = json.loads((ROOT / "frontend/public/demo/eval.json").read_bytes())
    assert shipped == results
    for arch in results["architectures"]:
        assert [row["id"] for row in arch["cases"]] == [case["id"] for case in cases]
        assert arch["summary"] == summarize(arch["cases"])
