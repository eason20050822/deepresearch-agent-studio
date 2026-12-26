"""沿注册表到实际工具验证传参边界、持久化和降级事件，全程不联网。"""

from unittest.mock import AsyncMock

import httpx
import pytest

from backend.observability import TraceRecorder
from backend.rag import HybridIndex
from backend.storage import Repository
from backend.tools import web
from backend.tools.catalog import build_registry


@pytest.fixture(scope="module")
def index():
    return HybridIndex()


@pytest.fixture
def store():
    db = Repository(":memory:")
    yield db
    db.close()


async def test_discovery_and_arguments(index, store):
    """暴露的只是工具参数，用户不能通过工具覆盖宿主权限或注入故障。"""
    registry = build_registry(index, store)
    tools = registry.list_tools()
    expected = {
        "hybrid_kb_search": {"query", "top_k", "mode"},
        "web_search_mock_or_live": {"query", "top_k"},
        "python_safe_calc": {"expression"},
        "memory_read_write": {"action", "key", "value"},
    }
    assert {tool["name"] for tool in tools} == expected.keys()
    for tool in tools:
        schema = tool["inputSchema"]
        assert tool["description"] and schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert schema["properties"].keys() == expected[tool["name"]]
    for name, args in [
        ("hybrid_kb_search", {"query": "BM25", "failures": 2}),
        ("web_search_mock_or_live", {"query": "BM25", "web_enabled": True}),
        ("memory_read_write", {"action": "write", "key": "偏好"}),
    ]:
        result = await registry.call(name, args)
        assert not result.ok and result.error == "invalid_arguments" and result.attempts == 0


async def test_calc_and_shared_memory(index, store):
    """多次构造注册表仍能读回同一 SQLite 中的记忆。"""
    registry = build_registry(index, store)
    calc = await registry.call("python_safe_calc", {"expression": "(125-100)/100*100"})
    assert calc.ok and calc.data["result"] == 25
    unsafe = await registry.call("python_safe_calc", {"expression": "open('file')"})
    assert not unsafe.ok and unsafe.retries == 0
    write = {"action": "write", "key": "偏好", "value": "先给对比表"}
    saved = await registry.call("memory_read_write", write)
    assert saved.ok and store.get_memory("偏好") == write["value"]
    read = await build_registry(index, store).call(
        "memory_read_write", {"action": "read", "key": "偏好"}
    )
    assert read.ok and read.data == saved.data


async def test_web_disabled_uses_local_bm25(index, store, monkeypatch):
    """关闭联网时即便配置了可用的提供商，也只返回离线证据。"""
    live = AsyncMock(side_effect=AssertionError("不应联网"))
    monkeypatch.setattr("backend.tools.catalog.live_search", live)
    result = await build_registry(index, store).call(
        "web_search_mock_or_live", {"query": "MI325X", "top_k": 2}
    )
    live.assert_not_called()
    assert result.ok and result.data["via"] == "local_fallback"
    assert result.data["hits"] == [h.model_dump() for h in index.search("MI325X", 2, "bm25")]


@pytest.mark.parametrize("status", [202, 401, 403, 429])
async def test_web_denied_falls_back_without_retries(index, store, monkeypatch, tmp_path, status):
    """拒绝响应即使含有形似搜索结果的 HTML 也不会被解析、重试或写入证据。"""
    monkeypatch.setattr(web, "_ENV", tmp_path / ".env")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    requests = []

    def reply(request):
        requests.append(request)
        return httpx.Response(
            status,
            text='<a class="result__a" href="https://example.org/">未核验</a>'
            '<a class="result__snippet">请先验证</a>',
        )

    async def search(query, top_k):
        return await web.live_search(query, top_k, transport=httpx.MockTransport(reply))

    monkeypatch.setattr("backend.tools.catalog.live_search", search)
    registry = build_registry(index, store, TraceRecorder("denied", store), web_enabled=True)
    registry.cooldown_s = 0  # 区分整次任务禁用与普通超时后的半开探测
    args = {"query": "RRF 倒数排名融合", "top_k": 2}
    first = await registry.call("web_search_mock_or_live", args)
    second = await registry.call("web_search_mock_or_live", args)
    assert len(requests) == 1
    assert first.error == "unavailable" and first.attempts == 1
    assert second.error == "circuit_open" and second.attempts == 0
    for result in (first, second):
        assert result.ok and result.degraded and result.retries == 0
        assert result.data["via"] == "local_fallback"
        assert result.data["hits"] == [
            h.model_dump() for h in index.search(args["query"], 2, "bm25")
        ]
    events = store.events("denied")
    assert [e["data"]["state"] for e in events if e["kind"] == "circuit"] == ["open"]
    assert all(e["kind"] != "retry" for e in events)


@pytest.mark.parametrize("failures,via", [(1, "hybrid"), (3, "local_fallback")])
async def test_retrieval_recovery_is_observable(index, store, failures, via):
    """一次瞬态错误应自愈，三次连续失败应有熔断事件和可溯源的备用结果。"""
    recorder = TraceRecorder("fault-test", store)
    registry = build_registry(index, store, recorder, failures=failures)
    args = {"query": "RRF 倒数排名融合", "top_k": 2}
    result = await registry.call("hybrid_kb_search", args)
    assert result.ok and result.degraded == (failures == 3)
    assert result.data["via"] == via and result.data["hits"][0]["doc_id"] == "rag-02"
    events = store.events("fault-test")
    start, end = events[0]["data"], events[-1]["data"]
    assert start["kind"] == "tool" and start["span_id"] == end["span_id"]
    assert start["inputs"] == args and end["output"] == result.data
    assert end["retries"] == min(failures, 2) == sum(e["kind"] == "retry" for e in events)
    assert any(e["kind"] == "circuit" and e["data"]["state"] == "open" for e in events) == (
        failures == 3
    )
