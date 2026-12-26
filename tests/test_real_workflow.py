"""保留真实模型的 HTTP 编解码、状态机和索引，仅以本地传输层代替付费网关。"""

import json

import httpx
import pytest

from backend.core.engine import ResearchEngine
from backend.llm import LLMClient, LLMConfig
from backend.models import RunRequest, State
from backend.rag import HybridIndex
from backend.storage import Repository

KEY = "workflow-test-only"
UNKNOWN = "unseen-document:p1:c1"
PLAN = {
    "tasks": [
        {"id": "discover", "question": "MCP 如何发现工具？"},
        {"id": "schema", "question": "MCP 如何描述入参？"},
        {"id": "audit", "question": "如何复核工具描述？", "depends_on": ["discover", "schema"]},
    ]
}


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


def decide(role, payload):
    """模型只根据工具本轮真正返回的片段选择证据，同时尝试夹带一个未知编号。"""
    if role == "Planner":
        return PLAN
    if role == "Researcher":
        if not payload["used"]:
            return {"action": "hybrid_kb_search", "query": "MCP 工具发现"}
        row = next(row for row in payload["observations"] if "tools/list" in row["text"])
        return {"action": "finish", "chunk_ids": [UNKNOWN, row["chunk_id"]]}
    if role == "Critic":
        return {"reject_ids": [], "gaps": []}
    ids = [row["id"] for row in payload["evidence"]]
    return {
        "order": [UNKNOWN, *ids],
        "summary": {"text": "虚构的研究结论", "refs": [UNKNOWN]},
        "conclusion": {
            "text": "MCP 客户端通过 tools/list 发现 87654 个工具。",
            "refs": ids[:1] or [UNKNOWN],
        },
    }


async def execute(engine, overrides=None):
    calls = []

    def handler(request):
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        assert request.url == "https://gateway.example/v1/chat/completions"
        messages = {m["role"]: m["content"] for m in json.loads(request.content)["messages"]}
        roles = ("Planner", "Researcher", "Critic", "Writer")
        role = next(name for name in roles if name in messages["system"])
        payload = json.loads(messages["user"])
        calls.append((role, payload))
        response = (overrides or {}).get(role, decide)(role, payload)
        content = response if isinstance(response, str) else json.dumps(response)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content, "reasoning_content": "private-test"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            },
        )

    config = LLMConfig(
        mode="real",
        base_url="https://gateway.example/v1",
        api_key=KEY,
        input_price_per_million=2,
        output_price_per_million=5,
    )
    request = RunRequest(
        question="MCP 如何发现工具？", mode="real", api_key=KEY, web=False, max_reflections=0
    )
    client = LLMClient(config, transport=httpx.MockTransport(handler))
    session = engine.prepare(request, client=client)
    run = await engine.execute(session, raise_errors=not overrides)
    events = engine.repository.events(run.trace_id)
    snapshot = engine.repository.get_run(run.trace_id)
    assert run.mode == snapshot["mode"] == "real"
    assert events[-1]["kind"] == "done" and events[-1]["data"]["state"] == run.state.value
    public = json.dumps([snapshot, events, engine.repository.list_memory()])
    assert KEY not in public and "private-test" not in public
    return run, calls, events


async def test_real_decisions_are_grounded_and_billed_once(engine):
    run, calls, events = await execute(engine)
    assert run.state == State.COMPLETED and run.outcome == "answered"
    assert run.plan.tasks[-1].depends_on == ["discover", "schema"]
    assert {role for role, _ in calls} == {"Planner", "Researcher", "Critic", "Writer"}
    assert any(payload["observations"] for role, payload in calls if role == "Researcher")
    assert len(run.citations) == 1
    source = run.citations[0]
    assert "tools/list" in source.text and "tools/list" in run.report
    assert UNKNOWN not in run.report and "虚构的研究结论" not in run.report
    assert "87654" not in run.report  # 即便引用有效，也不能插入原段落没有的数字。
    critic = next(payload for role, payload in calls if role == "Critic")
    writer = next(payload for role, payload in calls if role == "Writer")
    assert {c["chunk_id"] for c in critic["claims"]} == {source.chunk_id}
    assert {c["id"] for c in writer["evidence"]} == {source.chunk_id}

    # 一个网关响应对应一个模型节点和一条增量用量快照，父级 Span 不应重复记账。
    usage = [e["data"] for e in events if e["kind"] == "usage"]
    assert len(usage) == len(calls)
    assert all(not row["estimated"] for row in usage)
    assert usage[-1]["prompt_tokens"] == run.usage.prompt_tokens == 100 * len(calls)
    assert usage[-1]["completion_tokens"] == run.usage.completion_tokens == 20 * len(calls)
    assert usage[-1]["cost_usd"] == run.usage.cost_usd == pytest.approx(0.0003 * len(calls))


async def test_model_veto_cannot_be_undone_by_writer(engine):
    def veto(role, payload):
        return {"reject_ids": [c["chunk_id"] for c in payload["claims"]]}

    run, calls, _ = await execute(engine, {"Critic": veto})
    assert run.state == State.COMPLETED and run.outcome == "abstained"
    assert not run.citations and not run.review.accepted
    assert any(f.issue == "unsupported" for f in run.review.feedback)
    assert next(data for role, data in calls if role == "Writer")["evidence"] == []
    assert "虚构的研究结论" not in run.report


async def test_writer_cannot_reverse_a_fact_even_with_valid_source_and_similar_words(engine):
    def reverse(role, payload):
        source = payload["evidence"][0]
        sentence = source["text"].split("。")[0] + "。"
        assert "通过 tools/list" in sentence
        return {
            "summary": {"text": sentence.replace("通过", "不通过"), "refs": [source["id"]]},
            "conclusion": {"text": sentence, "refs": [source["id"]]},
        }

    run, _, _ = await execute(engine, {"Writer": reverse})
    assert run.outcome == "answered" and "不通过 tools/list" not in run.report
    assert "MCP 客户端通过 tools/list" in run.report.split("## 结论与局限")[1]


@pytest.mark.parametrize("agent", ["Planner", "Researcher", "Critic", "Writer"])
async def test_malformed_provider_reply_fails_without_offline_substitution(engine, agent):
    run, calls, events = await execute(engine, {agent: lambda *_: "not-json " + KEY})
    assert calls[-1][0] == agent
    assert run.state == State.FAILED and run.outcome == "failed" and not run.report
    assert any(e["kind"] == "error" and e["data"]["error_type"] == "LLMError" for e in events)


@pytest.mark.parametrize("action", ["web_search_mock_or_live", "memory_read_write"])
async def test_model_cannot_enable_web_or_write_memory(engine, action):
    engine.repository.put_memory("preference", "原偏好")
    run, _, events = await execute(
        engine, {"Researcher": lambda *_: {"action": action, "query": "改写偏好"}}
    )
    assert run.state == State.FAILED
    assert engine.repository.list_memory() == {"preference": "原偏好"}
    tools = [e["data"] for e in events if e["kind"] == "span_start" and e["data"]["kind"] == "tool"]
    assert all(
        tool["name"] == "memory_read_write" and tool["inputs"]["action"] == "read" for tool in tools
    )
