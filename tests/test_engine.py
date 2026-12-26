"""用真实语料、离线动作和内存 SQLite 验证工作流边界。"""

import asyncio
import re

import pytest

from backend.core.critic import check_evidence
from backend.core.engine import ResearchEngine
from backend.examples import EXAMPLES
from backend.models import Claim, Plan, RunRequest, State, Subtask
from backend.rag import HybridIndex
from backend.storage import Repository


@pytest.fixture(scope="module")
def index():
    return HybridIndex()


@pytest.fixture
def engine(index):
    repository = Repository(":memory:")
    try:
        yield ResearchEngine(repository, index)
    finally:
        repository.close()


def offline(question, **options):
    return RunRequest(question=question, mode="offline", **options)


def records(events, kind):
    return [event["data"] for event in events if event["kind"] == kind]


@pytest.mark.parametrize("question", [q for _, _, q in EXAMPLES], ids=[i for i, _, _ in EXAMPLES])
async def test_offline_reports_can_be_rebuilt_from_persisted_events(engine, question):
    session = engine.prepare(offline(question, context_budget=256))
    repo = engine.repository
    assert repo.get_run(session.run.trace_id)["state"] == "IDLE"
    run = await engine.execute(session, raise_errors=True)
    assert run.state == State.COMPLETED and run.outcome == "answered"
    assert repo.get_run(run.trace_id) == run.model_dump(mode="json")
    assert repo.get_memory("research:" + run.trace_id) in run.report

    events = repo.events(run.trace_id)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["kind"] == "done"
    assert records(events, "done")[0]["usage"] == run.usage.model_dump()
    assert [s["state"] for s in records(events, "state")] == [
        "IDLE",
        "PLANNING",
        "RESEARCHING",
        "CRITIC_REVIEW",
        *(["REFINING", "RESEARCHING", "CRITIC_REVIEW"] * run.reflections),
        "SYNTHESIZING",
        "COMPLETED",
    ]
    kinds = [e["kind"] for e in events]
    assert kinds.index("sources") < kinds.index("report_delta")
    assert "".join(d["text"] for d in records(events, "report_delta")) == run.report
    assert records(events, "sources")[0]["citations"] == [c.model_dump() for c in run.citations]

    # 从角标逐级定位到已取回的片段以及索引原文，避免只验证编号是否连续。
    assert run.citations and run.review.passed
    assert {int(i) for i in re.findall(r"\[(\d+)\]", run.report.split("## 参考来源")[0])} == {
        c.number for c in run.citations
    }
    accepted_ids = {claim.chunk_id for claim in run.review.accepted}
    for citation in run.citations:
        assert citation.chunk_id in accepted_ids
        hit = session.evidence[citation.chunk_id]
        assert citation.model_dump(exclude={"number"}) == hit.model_dump()
        doc = next(d for d in engine.index.documents if d.id == hit.doc_id)
        assert hit.text in doc.paragraphs[hit.paragraph - 1]
        assert (hit.title, hit.url, hit.source) == (doc.title, doc.url, doc.source)

    # 压缩的是模型观察窗口；原文档案仍可校验每个角标。
    assert run.usage.context_tokens <= run.usage.context_budget
    assert run.usage.compressions == len(records(events, "compression")) > 0
    assert len(session.window.retained_ids) < len(session.evidence)
    model_spans = [s for s in records(events, "span_end") if s["kind"] == "llm"]
    assert run.usage.prompt_tokens == sum(s["prompt_tokens"] for s in model_spans) > 0
    assert run.usage.completion_tokens == sum(s["completion_tokens"] for s in model_spans) > 0
    assert run.usage.cost_usd == 0


async def test_parallel_branches_keep_parentage_and_react_order(engine):
    run = await engine.run(offline("RRF 的排名常数有什么作用？"), raise_errors=True)
    events = engine.repository.events(run.trace_id)
    starts, ends = {}, {}
    for e in events:
        data = e["data"]
        if e["kind"] == "span_start":
            parent = data["parent_id"]
            if parent:
                assert parent in starts and parent not in ends
            else:
                assert data["kind"] == "run"
            starts[data["span_id"]] = e["seq"]
        elif e["kind"] == "span_end":
            assert data["duration_ms"] >= 0
            ends[data["span_id"]] = e["seq"]
            assert starts[data["span_id"]] < e["seq"]
    assert starts.keys() == ends.keys()

    branches = [
        d["span_id"]
        for d in records(events, "span_start")
        if d["kind"] == "agent" and d["agent"] == "Researcher"
    ]
    assert len(branches) >= 2 and starts[branches[1]] < ends[branches[0]]
    for branch in branches:
        # 不按全局相邻事件判断。多个 Worker 的动作可在同一条流上交替出现。
        sequence = [
            e["kind"]
            for e in events
            if (e["data"].get("span_id") == branch and e["kind"] in {"thought", "observation"})
            or (e["data"].get("parent_id") == branch and e["data"].get("kind") == "tool")
        ]
        assert sequence[:4] == ["thought", "span_start", "span_end", "observation"]


async def test_reversing_worker_completion_order_preserves_the_review_window(engine, monkeypatch):
    """不用墙钟碰运气，分别强制首批四个任务按正序、逆序取证。"""
    original = engine.researcher.research

    async def with_order(order):
        gates = {key: asyncio.Event() for key in order}
        gates[order[0]].set()

        async def ordered(session, task, *, correction=""):
            if task.id not in gates:
                return await original(session, task, correction=correction)
            await gates[task.id].wait()
            claims = await original(session, task, correction=correction)
            i = order.index(task.id)
            if i + 1 < len(order):
                gates[order[i + 1]].set()
            return claims

        monkeypatch.setattr(engine.researcher, "research", ordered)
        session = engine.prepare(offline(EXAMPLES[0][2], context_budget=760))
        run = await asyncio.wait_for(engine.execute(session, raise_errors=True), timeout=4)
        events = engine.repository.events(run.trace_id)
        observed = [item["task_id"] for item in records(events, "observation")]
        assert list(dict.fromkeys(observed))[: len(order)] == order
        return session.window.render(), run.usage, run.review, run.citations, run.report

    ids = ["q1", "q2", "q3", "q4"]
    assert await with_order(ids) == await with_order(ids[::-1])


@pytest.mark.parametrize("limit", [0, 1, 3])
async def test_unknown_topic_abstains_and_stops_when_evidence_stagnates(engine, limit):
    run = await engine.run(
        offline("Xylo77 深海种子的萌芽周期是多久？", max_reflections=limit), raise_errors=True
    )
    events = engine.repository.events(run.trace_id)
    assert run.outcome == "abstained" and run.state == State.COMPLETED
    assert not run.citations and not run.review.accepted
    assert any(f.issue == "gap" for f in run.review.feedback)
    assert run.reflections == len(records(events, "refine")) <= limit
    assert len(records(events, "review")) == run.reflections + 1
    if limit == 3:
        assert 0 < run.reflections < limit and records(events, "stop_refining")
    else:
        assert run.reflections == limit
    assert engine.repository.get_memory("research:" + run.trace_id) is None


async def test_conflict_preserves_both_sources_without_averaging(engine):
    run = await engine.run(offline("星浦芯片 B2 的吞吐量是多少？"), raise_errors=True)
    assert run.outcome == "conflict" and not run.review.passed
    assert any(f.issue == "conflict" for f in run.review.feedback)
    assert {c.doc_id for c in run.citations} == {"lab-01", "lab-02"}
    assert all(c.synthetic for c in run.citations)
    assert "620 token/s" in run.report and "840 token/s" in run.report
    assert "730 token/s" not in run.report and "冲突" in run.report


async def test_approval_pauses_before_search_then_runs_only_edited_tasks(engine):
    waiting = asyncio.Event()
    decision = asyncio.get_running_loop().create_future()

    async def approve(run):
        waiting.set()
        return await decision

    session = engine.prepare(offline("RRF 如何融合名次？", hitl=True))
    trace_id = session.run.trace_id
    execution = asyncio.create_task(engine.execute(session, approve, raise_errors=True))
    await asyncio.wait_for(waiting.wait(), timeout=3)
    edited = Plan(tasks=[Subtask(id="human", question="RRF 倒数排名融合的计算公式是什么？")])
    try:
        paused = engine.repository.get_run(trace_id)
        assert paused["awaiting_approval"] and paused["state"] == "PLANNING"
        assert len(paused["plan"]["tasks"]) >= 3
        assert not records(engine.repository.events(trace_id), "batch")
        assert not execution.done()
    finally:
        decision.set_result(edited)
        run = await asyncio.wait_for(execution, timeout=3)
    assert run.plan == edited and not run.awaiting_approval and run.state == State.COMPLETED
    events = engine.repository.events(trace_id)
    (approved,) = records(events, "approved")
    assert approved["plan"] == edited.model_dump()
    assert [b["tasks"] for b in records(events, "batch") if not b["refining"]] == [["human"]]


async def test_cancel_during_approval_closes_waiting_state(engine):
    waiting = asyncio.Event()

    async def hold(run):
        waiting.set()
        await asyncio.Event().wait()

    session = engine.prepare(offline("RRF 如何融合名次？", hitl=True))
    execution = asyncio.create_task(engine.execute(session, hold))
    await asyncio.wait_for(waiting.wait(), timeout=3)
    execution.cancel()
    with pytest.raises(asyncio.CancelledError):
        await execution
    saved = engine.repository.get_run(session.run.trace_id)
    assert saved["state"] == "FAILED" and not saved["awaiting_approval"]
    events = engine.repository.events(session.run.trace_id)
    assert events[-1]["kind"] == "done" and not records(events, "batch")
    assert any(
        s["kind"] == "approval" and s["status"] == "cancelled" for s in records(events, "span_end")
    )


async def test_cancel_during_stream_limits_history_to_published_content(engine, monkeypatch):
    session = engine.prepare(offline("RRF 如何融合名次？"))
    published = asyncio.Event()
    emit = session.trace.emit

    def observe(kind, **data):
        result = emit(kind, **data)
        if kind == "report_delta":
            published.set()
        return result

    monkeypatch.setattr(session.trace, "emit", observe)
    job = asyncio.create_task(engine.execute(session, stream_delay=1))
    await asyncio.wait_for(published.wait(), timeout=4)
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    trace_id = session.run.trace_id
    (delta,) = records(engine.repository.events(trace_id), "report_delta")
    saved = engine.repository.get_run(trace_id)
    assert saved["state"] == "FAILED" and saved["report"] == delta["text"]
    assert saved["citations"] and not engine.repository.get_memory("research:" + trace_id)


async def test_secret_crossing_chunk_boundary_is_redacted_before_streaming(engine, monkeypatch):
    marker = "sk-" + "illustrativefakedata"
    session = engine.prepare(offline(f"RRF 如何融合名次？ {marker}"))
    assert marker not in session.run.question
    original = engine.writer.write

    async def write_with_marker(s, review):
        await original(s, review)
        # 故意安排在第一片与第二片交界处，逐片正则均无法识别。
        s.run.report = "A" * 81 + " " + marker + " " + s.run.report

    monkeypatch.setattr(engine.writer, "write", write_with_marker)
    run = await engine.execute(session, raise_errors=True)
    events = engine.repository.events(run.trace_id)
    report = "".join(e["text"] for e in records(events, "report_delta"))
    assert report == engine.repository.get_run(run.trace_id)["report"] == run.report
    assert marker not in report and marker not in str(events)
    assert "[REDACTED]" in report


async def test_critic_gap_triggers_new_lookup_before_writer(engine, monkeypatch):
    # 给首次检索注入空结果，后续轮次仍从真实索引取证。
    original = engine.researcher.research

    async def miss_first(session, task, *, correction=""):
        if not correction:
            return []
        return await original(session, task, correction=correction)

    monkeypatch.setattr(engine.researcher, "research", miss_first)
    run = await engine.run(offline("RRF 如何融合名次？"), raise_errors=True)
    events = engine.repository.events(run.trace_id)
    first, last = records(events, "review")
    assert not first["passed"] and first["feedback"][0]["issue"] == "gap"
    assert records(events, "refine")[0]["queries"] == [first["feedback"][0]["query"]]
    assert last["passed"] and run.reflections == 1 and run.outcome == "answered"
    assert any("RRF" in c.text for c in run.citations)
    assert events[-1]["data"]["outcome"] == "answered"


async def test_injected_transient_failure_recovers_in_same_tool_span(engine):
    session = engine.prepare(offline("RRF 的排名常数有什么作用？"), failures=1)
    run = await engine.execute(session, raise_errors=True)
    events = engine.repository.events(run.trace_id)
    assert run.outcome == "answered"
    (retry,) = records(events, "retry")
    span = next(d for d in records(events, "span_end") if d["span_id"] == retry["span_id"])
    assert span["name"] == retry["tool"] == "hybrid_kb_search"
    assert span["attempts"] == 2 and span["retries"] == 1 and span["status"] == "ok"
    assert span["output"]["hits"]


async def test_failed_worker_joins_cancelled_siblings_before_terminal_event(engine, monkeypatch):
    blocked = asyncio.Event()
    cancelled = set()

    async def fail_one(session, task, **kwargs):
        if task.id == "q1":
            await blocked.wait()
            raise RuntimeError("内部异常不可进入事件正文")
        blocked.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.add(task.id)
            raise

    monkeypatch.setattr(engine.researcher, "research", fail_one)
    request = offline("RRF 的排名常数有什么作用？")
    run = await asyncio.wait_for(engine.run(request), timeout=3)
    assert run.state == State.FAILED and run.outcome == "failed"
    events = engine.repository.events(run.trace_id)
    (first,) = records(events, "batch")
    assert cancelled == set(first["tasks"]) - {"q1"} and cancelled
    assert not records(events, "review") and not records(events, "report_delta")
    assert events[-1]["kind"] == "done" and events[-1]["data"]["state"] == "FAILED"
    assert "内部异常不可进入事件正文" not in str(events)
    await asyncio.sleep(0)
    assert not engine.repository.events(run.trace_id, after=events[-1]["seq"])


def test_critic_rejects_invented_text_and_wrong_source_even_if_id_exists(engine):
    session = engine.prepare(offline("RRF 倒数排名融合的公式是什么？"))
    first, other = engine.index.search(session.run.question, top_k=2)
    session.observe([first, other], task_id="q1")
    valid = Claim(text=first.text, task_id="q1", chunk_id=first.chunk_id)
    session.claims = [
        valid,
        Claim(text="RRF 能保证每次检索结果都完全正确。", task_id="q2", chunk_id=first.chunk_id),
        Claim(text=first.text, task_id="q3", chunk_id=other.chunk_id),
        Claim(text=first.text, task_id="q4", chunk_id="invented:p1:c1"),
    ]
    review = check_evidence(session)
    assert review.accepted == [valid]
    assert {f.task_id for f in review.feedback if f.issue == "unsupported"} == {"q2", "q3", "q4"}
