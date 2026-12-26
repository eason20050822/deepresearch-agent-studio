"""验证持久化与 SSE 续传共同依赖的存储约束。"""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from backend.storage import Repository


def test_runs_and_memory_survive_reopen(tmp_path):
    path = tmp_path / "数据库" / "studio.sqlite"
    key = "偏好'; DROP TABLE runs; --"
    with closing(Repository(path)) as db:
        assert db.get_run("missing") is None
        assert db.get_memory(key) is None
        db.save_run({"trace_id": "a", "state": "IDLE"})
        db.save_run({"trace_id": "b", "state": "IDLE"})
        db.save_run({"trace_id": "a", "state": "COMPLETED", "question": "中文?"})
        db.put_memory(key, "旧")
        db.put_memory("language", "中文")
        db.put_memory(key, "新")
        db.append_event("a", {"type": "complete"})

    with closing(sqlite3.connect(path)) as check:
        assert check.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    with closing(Repository(path)) as db:
        assert [run["trace_id"] for run in db.list_runs()] == ["b", "a"]
        assert db.list_runs(1) == [db.get_run("b")]
        assert db.list_runs(-1) == []
        assert db.get_run("a") == {"trace_id": "a", "state": "COMPLETED", "question": "中文?"}
        assert db.list_memory(1) == {key: "新"}
        assert db.get_memory(key) == "新"
        assert db.list_memory() == {key: "新", "language": "中文"}
        assert db.append_event("a", {"type": "read"})["seq"] == 2


def test_in_memory_isolated_cursors_and_no_mutation():
    with closing(Repository(":memory:")) as db:
        event = {"trace_id": "old", "seq": 99, "data": [1]}
        first = db.append_event("a", event)
        assert first == {"trace_id": "a", "seq": 1, "data": [1]}
        assert event["trace_id"] == "old"
        first["data"].append(2)
        assert db.events("a")[0]["data"] == [1]
        assert db.append_event("b", event)["seq"] == 1
        with pytest.raises(ValueError):
            db.append_event("a", {"invalid": float("nan")})
        second = db.append_event("a", {"type": "retry"})
        assert second["seq"] == 2
        assert db.events("a", after=1) == [second]
        assert db.events("a", after=2) == []


def test_concurrent_writes_across_connections(tmp_path):
    path = tmp_path / "shared.db"
    with closing(Repository(path)) as left, closing(Repository(path)) as right:

        def emit(i):
            return (left if i % 2 else right).append_event("shared", {"i": i})

        with ThreadPoolExecutor(max_workers=8) as pool:
            written = list(pool.map(emit, range(64)))
        assert sorted(e["seq"] for e in written) == list(range(1, 65))
        assert left.events("shared") == sorted(written, key=lambda e: e["seq"])
        assert right.events("shared", after=63)[0]["seq"] == 64


def test_secrets_never_reach_disk_or_replay(tmp_path):
    secret = "canary_sensitive_12345"
    payload = {
        "trace_id": "task-12345678",
        "config": [{"apiKey": secret, "headers": {"X-API-KEY": secret}}],
        "tool_input": {"operation": "write", "key": "api_key", "value": secret},
        "log": f"Bearer {secret} https://example.org/?api_key={secret}",
        "input": f"OPENAI_API_KEY={secret}",
        "prompt_tokens": 100,
        "token_budget": 300,
    }
    with closing(Repository(tmp_path / "store.db")) as db:
        db.save_run(payload)
        item = db.append_event(payload["trace_id"], payload)
        db.put_memory("access_token", secret)
        db.put_memory("url", f"https://user:{secret}@example.org")
        assert payload["config"][0]["apiKey"] == secret
        assert item["prompt_tokens"] == 100 and item["token_budget"] == 300
        assert secret not in str(
            (item, db.list_runs(), db.events(payload["trace_id"]), db.list_memory())
        )
        # WAL 尚未合并时也不应出现明文。
        assert all(secret.encode() not in p.read_bytes() for p in tmp_path.glob("store.db*"))
