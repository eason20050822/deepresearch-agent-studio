"""协议与计量回归。不把一次运行的最高分硬编码成通过条件。"""

import json
from collections import Counter

import pytest

from backend.core.engine import ResearchEngine
from backend.eval.diagnostics import evidence_order, refinement, retrieval
from backend.eval.metrics import _matched
from backend.eval.report import render_report
from backend.eval.run_benchmark import HERE, ROOT, evaluate, inputs, summarize, verify_replay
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
    cases, data_hash, corpus_hash = inputs()
    results = json.loads((HERE / "results.json").read_bytes())
    assert results["dataset_sha256"] == data_hash
    assert results["corpus_sha256"] == corpus_hash
    shipped = json.loads((ROOT / "frontend/public/demo/eval.json").read_bytes())
    assert shipped == results
    report = (ROOT / "docs/EVAL_REPORT.md").read_text(encoding="utf-8")
    assert report == render_report(results).rstrip() + "\n"
    for arch in results["architectures"]:
        assert [row["id"] for row in arch["cases"]] == [case["id"] for case in cases]
        assert arch["summary"] == summarize(arch["cases"])
        if arch["id"] != "direct":
            assert results["evidence"][arch["id"]] == evidence_order(arch["cases"])


def test_replay_permits_timing_changes_but_detects_altered_claims():
    result = json.loads((HERE / "results.json").read_bytes())
    row = result["architectures"][0]["cases"][0]
    row["latency_ms"] += 1234
    result["architectures"][0]["summary"]["latency_ms"] += 1234 / 30
    verify_replay(result)
    row["report"] += "这是新加入的论断。"
    with pytest.raises(ValueError, match="report"):
        verify_replay(result)


def test_retrieval_deduplicates_per_question_and_excludes_unanswerables():
    index = HybridIndex()
    question = "MCP 如何发现工具？"
    h = index.search(question, top_k=1)[0]
    reference = {"doc_id": h.doc_id, "paragraph": h.paragraph}
    same = {"question": question, "facts": [reference, reference]}
    no_answer = {"id": "Z", "question": question, "facts": []}
    data = retrieval(index, [{"id": "X", **same}, {"id": "Y", **same}, no_answer])
    assert data["questions"] == data["targets"] == 2
    assert data["ranking"][-1]["hits"] == {"1": 2, "3": 2, "5": 2}
    assert all(row["hits"]["1"] <= row["hits"]["3"] <= row["hits"]["5"] for row in data["ranking"])


def test_report_positions_preserve_numbering_and_distinguish_absent_sources():
    first = {"doc_id": "example", "paragraph": 1}
    second = {"doc_id": "example", "paragraph": 2}
    observed = evidence_order(
        [
            {
                "id": "X",
                "facts": [first, first, second],
                "sources": ["example:p1:c1", "example:p1:c2", "example:p2:c1"],
            },
            {"id": "Y", "facts": [second], "sources": ["other:p2:c1"]},
            {"id": "Z", "facts": [], "sources": ["ignore:p2:c1"]},
        ]
    )
    assert observed == {
        "targets": 3,
        "first_two": 1,
        "found": 2,
        "cited": 3,
        "misses": [
            {"id": "X", "target": "example:p2", "position": 3},
            {"id": "Y", "target": "example:p2", "position": None},
        ],
    }


def test_ablation_keeps_gains_and_losses_even_with_equal_totals():
    default = [
        {
            "id": key,
            "passed": passed,
            "tokens": 7,
            "tool_calls": 2,
            "sources": [],
            "outcome": "answered",
        }
        for key, passed in (("one", True), ("two", False))
    ]
    disabled = [dict(row, passed=not row["passed"], tokens=5) for row in default]
    result = refinement(default, disabled)
    assert result["gained"] == ["one"] and result["lost"] == ["two"]
    assert result["disabled"] == {"passed": 1, "tokens": 5.0, "tools": 4}
    with pytest.raises(ValueError, match="配对"):
        refinement(default, disabled[::-1])
