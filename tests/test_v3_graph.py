"""反证流程的开发验证。测试不需要网络、外部模型或正式盲测资料。"""

import asyncio
from contextlib import closing

import pytest

from backend.claims.atoms import atomize
from backend.claims.engine import GraphResearchEngine
from backend.claims.falsifier import Falsifier, draft_sentences
from backend.claims.graph import reconcile
from backend.core.engine import ResearchEngine
from backend.eval.v3.data import make_index
from backend.models import Claim, Document, Review, RunRequest
from backend.storage import Repository
from backend.tools.registry import ToolResult

PARAGRAPHS = [
    "澄湖在2022年，按运营日口径，日均客流为12万人次；里程为40千米。",
    "澄湖在2023年，按运营日口径，日均客流为22万人次。",
    "澄湖在2023年，按运营日口径，日均客流为23万人次。",
    "澄湖在2023年，按周末口径，日均客流为8万人次。",
]
ASK = "按运营日口径，澄湖最新的日均客流有多少？"


def _index(paragraphs=PARAGRAPHS):
    return make_index(
        [
            Document(
                id=f"card{i}",
                topic="transport",
                title="澄湖示例",
                source=f"部门{i}",
                url=f"https://demo{i}.invalid",
                authority=0.95,
                published_at="2030-01-02",
                keywords=["澄湖"],
                paragraphs=[p],
            )
            for i, p in enumerate(paragraphs)
        ]
    )


async def test_real_tool_falsifier_sees_hidden_counter_without_mutating_model_inputs():
    index = _index()
    with closing(Repository(":memory:")) as repo:
        session = ResearchEngine(repo, index).prepare(RunRequest(question=ASK))
        original = index.chunks[0]
        session.observe([original], task_id="q1")
        initial = session.window.render()
        claim = Claim(text=original.text, chunk_id=original.chunk_id, task_id="q1")
        seeds = draft_sentences(session, Review(accepted=[claim]))
        forged = claim.model_copy(update={"text": "另一条不存在的断言。"})
        assert not draft_sentences(session, Review(accepted=[forged]))
        hunt = await Falsifier().examine(session, seeds)
        assert session.window.render() == initial and list(session.evidence) == [original.chunk_id]
        for owner in ("d1", "d2"):
            assert {log["direction"] for log in hunt.log if owner in log["drafts"]} == {
                "opposite",
                "latest",
                "exception",
            }
        events = repo.events(session.run.trace_id)
        actions = [
            e["data"]["inputs"]["query"]
            for e in events
            if e["kind"] == "span_end"
            and e["data"]["agent"] == "Falsifier"
            and e["data"]["kind"] == "tool"
        ]
        assert actions == [entry["query"] for entry in hunt.log]
        assert not any(e["data"].get("kind") == "llm" for e in events)
        draft = original.text + "[1]"
        old = reconcile(hunt, draft, {1: original.chunk_id}, visible_only=True)
        new = reconcile(hunt, draft, {1: original.chunk_id})
        assert old.outcome == "answered" and "12 万人次" in old.report
        assert new.outcome == "conflict"
        assert all(t in new.report for t in ["22万人次", "23万人次", "同口径记录存在冲突"])
        assert not any(t in new.report for t in ["8万人次", "12万人次", "40千米"])
        assert new.graph["labels"] == {"CONTESTED": 2}
        assert {e["relation"] for e in new.graph["edges"]} == {
            "OUTDATED",
            "SCOPE_MISMATCH",
            "SUPPORTS",
            "CONTRADICTS",
        }
        assert new.graph["cut"]["size"] == 2
        assert new.graph["cut"]["removed_citations"] == [original.chunk_id]
        assert new.graph["precision"]["claim_grounding_precision"] == 1


async def test_degraded_probe_causes_refusal_and_is_logged(monkeypatch):
    index = _index()
    with closing(Repository(":memory:")) as repo:
        session = ResearchEngine(repo, index).prepare(RunRequest(question=ASK))
        h = index.chunks[1]
        session.observe([h], task_id="q1")
        attempts = []

        async def broken(name, args, *, agent):
            assert agent == "Falsifier" and name == "hybrid_kb_search"
            attempts.append(args)
            return ToolResult(ok=False, error="timeout")

        monkeypatch.setattr(session.tools, "call", broken)
        hunt = await Falsifier().examine(session, atomize(h.text, h.chunk_id))
        assert len(hunt.log) == len(attempts) == 3 and not any(k["ok"] for k in hunt.log)
        final = reconcile(hunt, h.text + "[1]", {1: h.chunk_id})
        assert (
            final.outcome == "abstained" and not final.citations and "22万人次" not in final.report
        )
        assert final.graph["precision"]["claim_grounding_precision"] is None


async def test_writer_cannot_create_or_relabel_candidates():
    index = _index()
    with closing(Repository(":memory:")) as repo:
        session = ResearchEngine(repo, index).prepare(RunRequest(question=ASK))
        h = index.chunks[1]
        session.observe([h], task_id="q1")
        hunt = await Falsifier().examine(session, atomize(h.text, h.chunk_id))
        for report in (
            h.text + "[2]",
            h.text.replace("22", "222") + "[1]",
            "# " + h.text + "[1]\n\n## 参考来源\n\n" + h.text + "[1]",
            h.text,
        ):
            result = reconcile(hunt, report, {1: h.chunk_id})
            assert result.outcome == "abstained" and not result.citations


async def test_narrowing_not_arbitrary_cherry_picking():
    index = _index()
    with closing(Repository(":memory:")) as repo:
        engine = GraphResearchEngine(repo, index)
        requests = [
            "澄湖2023年各个时段的日均客流是多少？",
            "澄湖按小学生口径，2023年的日均客流是多少？",
            "澄湖的日均客流和里程在2022年分别是多少？",
        ]
        sessions = [engine.prepare(RunRequest(question=q, mode="offline")) for q in requests]
        first, second, third = await asyncio.gather(
            *(engine.execute(s, raise_errors=True) for s in sessions)
        )
        assert first.outcome == "conflict" and "8万人次" in first.report
        assert second.outcome == "abstained" and "无法确认" in second.report
        assert third.outcome == "answered" and len(third.citations) == 1
        assert "40 千米" in third.report and "12 万人次" in third.report
        assert [len(s.claim_graph["cut"]["obligations"]) for s in sessions] == [3, 0, 2]
        assert len({id(s.hunt) for s in sessions}) == 3
        for run in (first, second, third):
            events = repo.events(run.trace_id)
            markers = [e["kind"] for e in events]
            assert (
                markers.index("challenge") < markers.index("claim_graph") < markers.index("sources")
            )
            assert (
                "".join(e["data"]["text"] for e in events if e["kind"] == "report_delta")
                == run.report
            )
            assert not any(
                e["data"].get("kind") == "llm" and e["data"].get("agent") == "Falsifier"
                for e in events
            )


async def test_no_connection_from_unrelated_paper_to_a_different_bibliography():
    book = "MapWeave 的项目书目列出 arXiv:0000.12000。"
    correct = "论文 0000.12000 在2021年，按抽样口径，样本量为36个。"
    other = "论文 0000.34000 在2021年，按抽样口径，样本量为936个。"
    index = _index([book, correct, other])
    with closing(Repository(":memory:")) as repo:
        session = ResearchEngine(repo, index).prepare(
            RunRequest(question="MapWeave 的论文编号和记录的样本量分别是多少？")
        )
        session.observe(index.chunks, task_id="q1")
        ref = {i: h.chunk_id for i, h in enumerate(index.chunks, 1)}
        seeds = [r for h in index.chunks for r in atomize(h.text, h.chunk_id)]
        hunt = await Falsifier().examine(session, seeds)
        report = book + "[1]" + correct + "[2]" + other + "[3]"
        result = reconcile(hunt, report, ref)
        assert (
            result.outcome == "answered"
            and "36个" in result.report
            and "936个" not in result.report
        )
        assert len(result.citations) == 2 and result.graph["cut"]["removed_citations"] == [ref[3]]
        unlinked = reconcile(hunt, correct + "[2]", ref)
        assert unlinked.outcome == "abstained"
        incomplete = reconcile(hunt, book + "[1]", ref)
        assert incomplete.outcome == "partial"
        assert "无法确认" in incomplete.report and len(incomplete.citations) == 1


def test_structured_gold_cannot_be_injected_into_retrieval_cards():
    doc = _index().documents[0]
    with pytest.raises(ValueError):
        make_index([doc])


def test_annotation_bridge_requires_an_unrevealed_key_and_distinct_source_urls():
    from backend.eval.v3.data import Fact, check_bridge
    from backend.rag import HybridIndex

    a, b, c = _index(
        [
            "MapWeave 的项目书目列出 arXiv:0000.12000。",
            "论文 0000.12000 在2021年，按抽样口径，样本量为36个。",
            "论文 0000.34000 在2021年，按抽样口径，样本量为936个。",
        ]
    ).documents
    a = a.model_copy(update={"topic": "bibliography", "title": "MapWeave"})
    b = b.model_copy(update={"topic": "finding"})
    question = "MapWeave 的论文编号和记录的样本量分别是多少？"
    facts = [
        Fact(label="编号", terms=["0000.12000"], documents=[a.id]),
        Fact(label="样本量", terms=["36个"], documents=[b.id]),
    ]
    index = HybridIndex([a, b])
    check_bridge(question, facts, index)
    with pytest.raises(ValueError):
        check_bridge(question + "0000.12000", facts, index)
    for change in ({"paragraphs": c.paragraphs}, {"url": a.url}):
        with pytest.raises(ValueError):
            check_bridge(question, facts, HybridIndex([a, b.model_copy(update=change)]))


async def test_posthoc_controls_use_identical_draft_and_matched_search_budget():
    from backend.eval.v3.controls import diagnostic
    from backend.eval.v3.trial import _searches

    index = _index()
    with closing(Repository(":memory:")) as repo:
        engine = GraphResearchEngine(repo, index)
        session = engine.prepare(RunRequest(question=ASK, mode="offline"))
        await engine.execute(session, raise_errors=True)
        searches = _searches(repo.events(session.run.trace_id))
        trial = {"graph": session.claim_graph, "failed": False, "searches": searches}
        old = diagnostic(trial, ASK, index, repeat=False)
        repeat = diagnostic(trial, ASK, index, repeat=True)
        assert not any(s["agent"] == "Falsifier" for s in old["searches"])
        assert len(repeat["searches"]) == len(searches)
        assert all(
            s["query"] == ASK and s["mode"] == "hybrid" and s["top_k"] == 8
            for s in repeat["searches"]
            if s["agent"] == "Repeat"
        )
        assert "tokens" not in old and "wall_ms" not in repeat
        probes = [s for s in searches if s["agent"] == "Falsifier"]
        probes[0]["query"] = "篡改后的检索"
        with pytest.raises(ValueError, match="计划"):
            diagnostic(trial, ASK, index, repeat=True)
