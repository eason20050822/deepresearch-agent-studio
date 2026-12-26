"""用普通上下文管理器记录可持久化的 Span 树，独立于 Web 框架。"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import uuid4


class EventStore(Protocol):
    def append_event(self, trace_id: str, event: dict) -> dict:
        """持久化事件，返回包含递增 seq 的副本。"""
        ...


# 不要仅按 token 子串过滤，否则 prompt_tokens 等正常计量也会消失。
_PRIVATE_KEYS = {
    "apikey",
    "authorization",
    "password",
    "secret",
    "token",
    "accesstoken",
    "refreshtoken",
    "cookie",
    "setcookie",
    "privatekey",
    "clientsecret",
    "chainofthought",
    "reasoningcontent",
    "reasoning",
    "traceback",
}
_SECRET_TEXT = re.compile(
    r"(?i)\b(?:bearer\s+|basic\s+|sk-)[a-z0-9_.~+/=-]+"
    r"|\b(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[^\s&]+"
)


def _public(value: Any, depth: int = 0) -> Any:
    """复制为 JSON 安全快照。调用方只传动作摘要，不传原始模型推理或凭据。"""
    if depth > 16:
        return "[depth limit]"
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            normalized = re.sub("[^a-z]", "", str(key).lower())
            private = normalized in _PRIVATE_KEYS or normalized.endswith("apikey")
            result[str(key)] = "[redacted]" if private else _public(item, depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [_public(item, depth + 1) for item in value]
    if isinstance(value, str):
        return _SECRET_TEXT.sub("[redacted]", value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    # 异常对象和 HTTP 客户端等的 repr 可能携带完整 URL、请求头或堆栈。
    return "[unsupported]"


class Span:
    """finish 只暂存结果，退出 with 时统一结算耗时并落库一次。"""

    def __init__(self, span_id: str, parent_id: str | None) -> None:
        self.span_id = span_id
        self.parent_id = parent_id
        self.result: dict = {}
        self.finish()

    def finish(
        self,
        output: Any = None,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cost_usd: float = 0.0,
        retries: int = 0,
        status: str = "ok",
        **details: Any,
    ) -> None:
        self.result = {
            **details,
            "output": output,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost_usd": cost_usd,
            "retries": retries,
            "status": status,
        }


class TraceRecorder:
    """每个任务一个记录器，SQLite 是 SSE 断线续传的唯一事件序列来源。"""

    def __init__(self, trace_id: str, repository: EventStore) -> None:
        self.trace_id = trace_id
        self.repository = repository
        self._origin = time.perf_counter()
        # asyncio 创建 Task 时复制当前上下文。多个并发检索继承同一个父节点，
        # 之后各自 push/pop 不会像共享 list 栈一样串到另一个 worker。
        self._current: ContextVar[str | None] = ContextVar("span_id", default=None)

    def _elapsed(self) -> float:
        # 相对耗时采用单调时钟，避免系统时钟校准导致负耗时。
        return round((time.perf_counter() - self._origin) * 1000, 3)

    def _write(self, kind: str, data: dict) -> dict:
        event = {
            "trace_id": self.trace_id,
            "kind": kind,
            "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "elapsed_ms": self._elapsed(),
            "data": _public(data),
        }
        return self.repository.append_event(self.trace_id, event)

    def emit(self, kind: str, **data: Any) -> dict:
        if self._current.get() is not None:
            data.setdefault("span_id", self._current.get())
        return self._write(kind, data)

    @contextmanager
    def span(
        self,
        name: str,
        agent: str,
        inputs: dict | None = None,
        kind: str = "agent",
    ) -> Iterator[Span]:
        span = Span(uuid4().hex, self._current.get())
        common = {
            "span_id": span.span_id,
            "parent_id": span.parent_id,
            "name": name,
            "agent": agent,
            "kind": kind,
            "inputs": _public(inputs or {}),
            "started_ms": self._elapsed(),
        }
        self._write("span_start", {**common, "status": "running"})
        token = self._current.set(span.span_id)
        try:
            yield span
        except BaseException as error:
            # 取消也需闭合节点并向上抛出。异常消息可能包含带密钥的请求 URL。
            cancelled = isinstance(error, asyncio.CancelledError)
            # 即使 finish() 后又抛出异常，也不能遗留未发布的输出或自定义详情。
            usage = {
                key: span.result[key]
                for key in ("prompt_tokens", "completion_tokens", "cost_usd", "retries")
            }
            span.finish(
                **usage,
                status="cancelled" if cancelled else "error",
                error_type=type(error).__name__,
            )
            raise
        finally:
            self._current.reset(token)
            duration = round(self._elapsed() - common["started_ms"], 3)
            self._write("span_end", {**span.result, **common, "duration_ms": duration})
