"""用真实 ASGI 生命周期和独立 SQLite 文件验证 HTTP、SSE 消息及审批边界。"""

import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.models import Run, State
from backend.storage import Repository

QUESTION = "MCP 客户端通过哪个方法发现工具？"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "studio.db", stream_delay=0)) as api:
        yield api


def _submit(api, **options):
    response = api.post("/api/runs", json={"mode": "offline", "question": QUESTION, **options})
    assert response.status_code == 202, response.text
    return "/api/runs/" + response.json()["trace_id"]


def _pending(api):
    """主动等到检查点落库才审批，不假定 CPU 用时或事件循环调度顺序。"""
    path = _submit(api, hitl=True)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        snapshot = api.get(path).json()
        if snapshot["awaiting_approval"]:
            assert snapshot["state"] == "PLANNING"
            assert len(snapshot["plan"]["tasks"]) >= 3
            return path
        time.sleep(0.01)
    pytest.fail("审批检查点未按时出现")


def _events(api, path, **kwargs):
    """按 SSE 帧解析 HTTP 响应，并验证浏览器续传 ID 与库内序号相同。"""
    response = api.get(path + "/events", **kwargs)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "no-cache" in response.headers["cache-control"]
    events = []
    for frame in response.text.split("\n\n"):
        if not frame or frame.startswith(":"):
            continue
        event_id, data = frame.splitlines()
        event = json.loads(data.removeprefix("data: "))
        assert event_id == f"id: {event['seq']}"
        assert path.endswith("/" + event["trace_id"])
        events.append(event)
    return events


def test_sse_real_frames_replay_and_resume(client):
    path = _submit(client)
    events = _events(client, path)
    snapshot = client.get(path).json()
    assert snapshot["state"] == "COMPLETED"
    assert snapshot["citations"] and snapshot["report"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[0]["data"]["state"] == "IDLE"
    assert events[-1]["kind"] == "done"
    assert events[-1]["data"]["state"] == "COMPLETED"
    assert events == client.get(path + "/trace").json()
    assert snapshot["report"] == "".join(
        e["data"]["text"] for e in events if e["kind"] == "report_delta"
    )

    # 前端断线前的请求仍带 after 时，以两个游标中的较大者为准。
    cursor = len(events) // 2
    resumed = _events(client, path, headers={"Last-Event-ID": str(cursor)}, params={"after": 1})
    assert resumed == events[cursor:]
    assert _events(client, path, params={"after": len(events)}) == []
    assert client.get(path + "/trace", params={"after": cursor}).json() == resumed


def test_invalid_resume_cursor_is_client_error(client):
    path = _submit(client)
    for value in ("abc", "-3", str(2**63)):
        response = client.get(path + "/events", headers={"Last-Event-ID": value})
        assert response.status_code in (400, 422)
    for name in ("trace", "events"):
        for after in (-1, 2**63):
            response = client.get(f"{path}/{name}", params={"after": after})
            assert response.status_code in (400, 422)


def test_approve_edited_outline_once(client):
    path = _pending(client)
    assert not any(e["kind"] == "batch" for e in client.get(path + "/trace").json())
    task = {"id": "custom", "question": QUESTION, "priority": 1, "depends_on": []}
    cyclic = {"tasks": [{**task, "depends_on": ["custom"]}]}
    assert client.post(path + "/approve", json=cyclic).status_code == 422
    assert client.get(path).json()["awaiting_approval"]
    edited = {"tasks": [task]}
    assert client.post(path + "/approve", json=edited).json() == {"approved": True}
    assert client.post(path + "/approve", json=edited).status_code == 409
    events = _events(client, path)
    kinds = [e["kind"] for e in events]
    assert kinds.index("plan") < kinds.index("approved") < kinds.index("batch")
    assert next(e["data"]["tasks"] for e in events if e["kind"] == "batch") == ["custom"]
    snapshot = client.get(path).json()
    assert snapshot["plan"] == edited and snapshot["state"] == "COMPLETED"
    assert not snapshot["awaiting_approval"]


def test_cancel_pending_run_does_not_affect_another(client):
    path, other = _pending(client), _pending(client)
    cancelled = client.post(path + "/cancel").json()
    assert cancelled["state"] == "FAILED" and not cancelled["awaiting_approval"]
    assert _events(client, path)[-1]["data"]["state"] == "FAILED"
    assert client.post(path + "/cancel").status_code == 409
    assert client.get(other).json()["awaiting_approval"]
    assert client.get("/api/runs?limit=1").json()[0]["trace_id"] == other.split("/")[-1]


def test_capacity_rejection_leaves_no_phantom_run(client):
    # 审批暂停使每个名额都稳定占用，便于验证限流和取消后的名额回收。
    waiting = [_pending(client) for _ in range(8)]
    response = client.post("/api/runs", json={"question": QUESTION, "mode": "offline"})
    assert response.status_code == 429
    assert len(client.get("/api/runs").json()) == len(waiting)
    assert client.post(waiting[0] + "/cancel").status_code == 200
    assert _pending(client) not in waiting


def test_approval_timeout_closes_stream(tmp_path):
    with TestClient(create_app(tmp_path / "short.db", approval_timeout=0.02)) as api:
        path = _submit(api, hitl=True)
        events = _events(api, path)
        assert events[-1]["kind"] == "done" and events[-1]["data"]["state"] == "FAILED"
        assert "超时" in api.get(path).json()["error"]


def test_validation_and_history_never_echo_credentials(client):
    marker = "unit-test-only-29381"
    payload = {"question": QUESTION, "api_key": marker}
    for invalid in (
        {"mode": "offline", "question": " "},
        {"mode": "offline", "context_budget": -1},
        {"mode": "real", "base_url": "http://example.invalid/v1"},
    ):
        response = client.post("/api/runs", json={**payload, **invalid})
        assert response.status_code == 422
        assert marker not in response.text
    assert client.get("/api/runs").json() == []
    path = _submit(client, api_key=marker)
    for url in (path + "/events", path, path + "/trace", "/api/runs", "/api/memory"):
        assert marker not in client.get(url).text


def test_restart_keeps_memory_and_marks_only_interrupted_runs(tmp_path):
    database = tmp_path / "restart.db"
    value = "请说明数字的单位与适用范围"
    with TestClient(create_app(database, stream_delay=0)) as api:
        assert api.put("/api/memory/preference", json={"value": value}).status_code == 200
        path = _submit(api)
        events = _events(api, path)
        assert "research:" + events[0]["trace_id"] in api.get("/api/memory").json()["recent"]

    # 直接准备一个没有终态事件的持久化检查点，模拟进程骤停。
    store = Repository(database)
    run = Run(question=QUESTION, mode="offline", state=State.PLANNING, awaiting_approval=True)
    store.save_run(run.model_dump(mode="json"))
    store.close()
    pending = "/api/runs/" + run.trace_id
    for _ in range(2):
        with TestClient(create_app(database, stream_delay=0)) as api:
            assert api.get("/api/memory").json()["preference"] == value
            assert api.get(path).json()["state"] == "COMPLETED"
            assert _events(api, path) == events
            assert api.get(pending).json()["state"] == "FAILED"
            assert [e["kind"] for e in _events(api, pending)] == ["done"]


def test_local_cors_and_unregistered_run_errors(client):
    origin = "http://127.0.0.1:5173"
    headers = {"Origin": origin, "Access-Control-Request-Method": "POST"}
    preflight = client.options("/api/runs", headers=headers)
    assert preflight.headers["access-control-allow-origin"] == origin
    headers["Origin"] = "https://example.invalid"
    assert client.options("/api/runs", headers=headers).status_code == 400
    assert client.get("/api/health", headers={"Host": "example.invalid"}).status_code == 400
    for suffix in ("", "/events", "/trace"):
        assert client.get("/api/runs/missing" + suffix).status_code == 404
    assert client.post("/api/runs/missing/cancel").status_code == 404


def test_api_metadata_and_search_channels(client):
    health = client.get("/api/health").json()
    corpus = client.get("/api/corpus").json()
    assert health["ok"] and health["chunks"] == corpus["chunks"]
    assert health["documents"] == len(corpus["documents"]) >= 45
    assert len(client.get("/api/examples").json()) == 5
    tools = client.get("/api/mcp/tools").json()["tools"]
    assert {t["name"] for t in tools} == {
        "hybrid_kb_search",
        "web_search_mock_or_live",
        "python_safe_calc",
        "memory_read_write",
    }
    assert all(t["inputSchema"]["type"] == "object" for t in tools)
    for channel in ("bm25", "vector", "rrf", "hybrid"):
        params = {"q": "RRF 倒数排名融合", "mode": channel, "top_k": 3}
        hits = client.get("/api/search", params=params).json()
        assert len(hits) == 3 and all(h["text"] and h["chunk_id"] for h in hits)
        assert any(h["doc_id"] == "rag-02" for h in hits)
        if channel != "hybrid":
            assert all(h["score"] == h[channel] for h in hits)
    assert client.get("/api/search?q=test&mode=invalid").status_code == 422
