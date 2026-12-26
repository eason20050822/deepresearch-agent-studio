"""用回环 HTTP 服务同时接收两个 real 任务，验证各自的地址、密钥、用量和历史。"""

import json
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Barrier, BrokenBarrierError, Thread

import pytest
from fastapi.testclient import TestClient

from backend.llm import config
from backend.main import create_app

QUESTION = "RRF 倒数排名融合如何计算？"
KEY = "request-only-test-key"
HOST_KEY = "environment-only-test-key"
PRIVATE = "provider-private-field"


def _reply(role, payload):
    if role == "Planner":
        return {
            "tasks": [
                {"id": "a", "question": "RRF 公式是什么？"},
                {"id": "b", "question": "名次从多少开始？"},
                {"id": "c", "question": "未入榜如何处理？", "depends_on": ["a", "b"]},
            ]
        }
    if role == "Researcher":
        if not payload["used"]:
            return {"action": "hybrid_kb_search", "query": QUESTION}
        ids = [h["chunk_id"] for h in payload["observations"] if "1/(k+rank)" in h["text"]]
        return {"action": "finish", "chunk_ids": ids}
    if role == "Critic":
        return {"reject_ids": [], "gaps": []}
    return {"order": [h["id"] for h in payload["evidence"]]}


@pytest.fixture
def gateway(monkeypatch, tmp_path):
    # 隔离机器上的配置。用伪造的宿主凭据检查换地址时是否误转发。
    monkeypatch.setattr(config, "_ENV_PATH", tmp_path / "absent.env")
    for name in config._VARS.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("OPENAI_API_KEY", HOST_KEY)
    calls = []
    planners = Barrier(2, timeout=8)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            system, user = body["messages"]
            roles = ("Planner", "Researcher", "Critic", "Writer")
            role = next(r for r in roles if r in system["content"])
            model = body["model"]
            calls.append((model, role, self.path, self.headers.get("Authorization")))
            # 两次规划请求都到达才能返回，确定两套配置确实同时在用。
            if role == "Planner":
                try:
                    planners.wait()
                except BrokenBarrierError:
                    self.send_error(503, "Planner requests did not overlap")
                    return
            data = _reply(role, json.loads(user["content"]))
            message = {
                "content": json.dumps(data, ensure_ascii=False),
                "reasoning_content": PRIVATE,
            }
            usage = {"prompt_tokens": 17 if model == "keyed" else 31, "completion_tokens": 4}
            raw = json.dumps(
                {"choices": [{"message": message}], "usage": usage}, ensure_ascii=False
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", calls
        finally:
            server.shutdown()
            thread.join(timeout=3)
            assert not thread.is_alive()


def test_parallel_real_runs_use_separate_gateway_settings(gateway, tmp_path):
    base, calls = gateway
    database = tmp_path / "runs.db"
    paths = {}
    with TestClient(create_app(database, stream_delay=0)) as api:
        for model, key in (("keyed", KEY), ("local", None)):
            options = {"base_url": f"{base}/{model}/v1/", "model": model, "api_key": key}
            payload = {"mode": "real", "question": QUESTION, "web": False, **options}
            response = api.post("/api/runs", json=payload)
            assert response.status_code == 202
            paths[model] = "/api/runs/" + response.json()["trace_id"]

        for model, path in paths.items():
            stream = api.get(path + "/events").text
            run = api.get(path).json()
            assert run["mode"] == "real" and run["state"] == "COMPLETED"
            assert run["outcome"] == "answered" and "1/(k+rank)" in run["report"]
            assert [s["doc_id"] for s in run["citations"]] == ["rag-02"]
            roles = Counter(role for name, role, _, _ in calls if name == model)
            assert roles == {"Planner": 1, "Researcher": 6, "Critic": 1, "Writer": 1}
            assert run["usage"]["prompt_tokens"] == roles.total() * (17 if model == "keyed" else 31)
            assert run["usage"]["completion_tokens"] == roles.total() * 4
            assert all(marker not in stream for marker in (KEY, HOST_KEY, PRIVATE))

    for model, _, path, auth in calls:
        assert path == f"/{model}/v1/chat/completions"
        assert auth == (f"Bearer {KEY}" if model == "keyed" else None)
    saved = database.read_bytes()
    assert all(marker.encode() not in saved for marker in (KEY, HOST_KEY, PRIVATE))
