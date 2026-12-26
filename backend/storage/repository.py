"""SQLite 持久层。每个 Repository 共用一个连接，内存库也能跨线程读取。"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from threading import Lock
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id       INTEGER PRIMARY KEY,
    trace_id TEXT NOT NULL UNIQUE,
    body     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    trace_id TEXT NOT NULL,
    seq      INTEGER NOT NULL CHECK (seq > 0),
    body     TEXT NOT NULL,
    PRIMARY KEY (trace_id, seq)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS memory (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL
);
"""

_MASK = "[REDACTED]"
# 保留 prompt_tokens、token_budget 等计量字段。兼容 apiKey、X-API-Key、OPENAI_API_KEY。
_SECRET_FIELD = re.compile(
    r"(?:apikey|authorization|password|secret|accesstoken|refreshtoken|apitoken|"
    r"authtoken|authkey|privatekey|cookie|credentials)$|^(?:auth|token)$"
)
_INLINE_SECRET = re.compile(
    r"""(?i)\bbearer\s+[\w.+/=-]+|authorization:\s*basic\s+\S+|(?<![a-z0-9])sk-[a-z0-9_-]{8,}"""
    r"""|(?<![a-z0-9])(?:api[_-]?key|access[_-]?token|token|password|secret)"""
    r"""["']?\s*[:=]\s*["']?[^\s&"',}]+|(?<=://)[^/\s:@]+:[^/\s@]+@"""
)


def _secret_field(name: str) -> bool:
    return bool(_SECRET_FIELD.search(re.sub("[^a-z0-9]", "", name.lower())))


def _redact(value: Any, name: str = "") -> Any:
    """在序列化之前脱敏，避免敏感字段进入主库、WAL 或 SSE 的返回值。"""
    if _secret_field(name):
        return _MASK
    if isinstance(value, dict):
        clean = {str(k): _redact(v, str(k)) for k, v in value.items()}
        # memory_read_write 的工具入参也会写入 Trace，键名可能是用户指定的。
        if "value" in value and _secret_field(str(value.get("key", ""))):
            clean["value"] = _MASK
        return clean
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _INLINE_SECRET.sub(_MASK, value)
    return value


def _encode(data: dict) -> str:
    # 不接受 NaN/Infinity，浏览器 JSON.parse 也无法解析它们。
    return json.dumps(_redact(data), ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _identifier(name: str) -> str:
    # 标识符会单独写入索引列，不能只对 JSON 内容脱敏。
    if not isinstance(name, str) or not name.strip() or _redact(name) != name:
        raise ValueError("标识符不能为空或包含凭证")
    return name


class Repository:
    """短事务保护写入，读取时直接返回快照，不在网络等待期间占用数据库锁。"""

    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._db = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
        with self._db:
            # 文件库使用 WAL 支持并发读写；内存库由 SQLite 自动保留 memory 模式。
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def save_run(self, run: dict) -> None:
        """幂等替换完整任务快照。保留原始行号，更新状态不会更改创建顺序。"""
        trace_id = _identifier(run["trace_id"])
        body = _encode(run)
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO runs(trace_id, body) VALUES (?, ?) "
                "ON CONFLICT(trace_id) DO UPDATE SET body=excluded.body",
                (trace_id, body),
            )

    def get_run(self, trace_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM runs WHERE trace_id=?", (trace_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_runs(self, limit: int = 30) -> list[dict]:
        """按创建顺序倒序列出任务，负数上限按 0 处理。"""
        with self._lock:
            rows = self._db.execute(
                "SELECT body FROM runs ORDER BY id DESC LIMIT ?", (max(0, limit),)
            ).fetchall()
        return [json.loads(body) for (body,) in rows]

    def unfinished_runs(self) -> list[dict]:
        """仅启动时调用。老任务也可能还在等待审批，不依赖最近 N 条记录的顺序。"""
        with self._lock:
            rows = self._db.execute(
                "SELECT body FROM runs WHERE json_extract(body, '$.state') "
                "NOT IN ('COMPLETED', 'FAILED')"
            ).fetchall()
        return [json.loads(body) for (body,) in rows]

    def append_event(self, trace_id: str, event: dict) -> dict:
        """给事件分配任务内连续序号，返回与历史回放一致的脱敏副本。"""
        trace_id = _identifier(trace_id)
        body = _encode({k: v for k, v in event.items() if k not in {"trace_id", "seq"}})
        with self._lock, self._db:
            # Python 锁只保护当前连接。先申请 SQLite 写锁再读最大序号，
            # 另一连接即便同时向同一任务追加事件，也不会分配到相同的 seq。
            self._db.execute("BEGIN IMMEDIATE")
            seq = self._db.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE trace_id=?", (trace_id,)
            ).fetchone()[0]
            self._db.execute(
                "INSERT INTO events(trace_id, seq, body) VALUES (?, ?, ?)", (trace_id, seq, body)
            )
        return dict(json.loads(body), trace_id=trace_id, seq=seq)

    def events(self, trace_id: str, after: int = 0) -> list[dict]:
        """after 对应 SSE Last-Event-ID，严格大于该游标，断线重连不会重复投递。"""
        with self._lock:
            rows = self._db.execute(
                "SELECT seq, body FROM events WHERE trace_id=? AND seq>? ORDER BY seq",
                (trace_id, after),
            ).fetchall()
        return [dict(json.loads(body), trace_id=trace_id, seq=seq) for seq, body in rows]

    def put_memory(self, key: str, value: str) -> None:
        """偏好以键覆盖，重新分配行号使最近更新的偏好排在最前。"""
        key = _identifier(key)
        safe_value = _redact(value, key)
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO memory(name, value) VALUES (?, ?)", (key, safe_value)
            )

    def get_memory(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM memory WHERE name=?", (key,)).fetchone()
        return row[0] if row else None

    def list_memory(self, limit: int = 20) -> dict[str, str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT name, value FROM memory ORDER BY id DESC LIMIT ?", (max(0, limit),)
            ).fetchall()
        return dict(rows)
