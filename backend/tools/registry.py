"""任务内的工具注册、超时重试与熔断。只允许调用启动时显式注册的函数。"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from backend.observability import TraceRecorder

Handler = Callable[[Any], Awaitable[dict]]


class ToolUnavailable(ConnectionError):
    """提供方拒绝了服务。本次研究内禁用主路径，不再尝试同一凭据或发起探测。"""


class ToolResult(BaseModel):
    """attempts 仅计算主工具的实际执行次数，降级成功时保留故障码。"""

    ok: bool
    data: dict = Field(default_factory=dict)
    retries: int = 0
    degraded: bool = False
    error: str | None = None
    attempts: int = 0


@dataclass
class _Tool:
    description: str
    schema: type[BaseModel]
    handler: Handler
    fallback: Handler | None
    failures: int = 0
    open_until: float | None = None
    probing: bool = False
    generation: int = 0


class ToolRegistry:
    """单事件循环内共享注册表。主工具和回退函数都须支持协作式取消。"""

    def __init__(
        self,
        recorder: TraceRecorder | None = None,
        *,
        retries: int = 2,
        timeout_s: float = 5.0,
        failure_threshold: int = 3,
        cooldown_s: float = 20,
        backoff_s: float = 0.04,
    ):
        if retries < 0 or failure_threshold < 1:
            raise ValueError("重试次数须非负，熔断阈值须为正")
        if timeout_s <= 0 or any(
            not math.isfinite(t) or t < 0 for t in (timeout_s, cooldown_s, backoff_s)
        ):
            raise ValueError("超时须为正，冷却与退避时长须非负且有限")
        self._tools: dict[str, _Tool] = {}
        self.recorder = recorder
        self.retries = retries
        self.timeout_s = timeout_s
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self.backoff_s = backoff_s

    def register(
        self,
        name: str,
        description: str,
        schema: type[BaseModel],
        handler: Handler,
        fallback: Handler | None = None,
    ) -> None:
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", name) or name in self._tools:
            raise ValueError("工具名称无效或已经注册")
        self._tools[name] = _Tool(description, schema, handler, fallback)

    def list_tools(self) -> list[dict]:
        """对应 MCP tools/list 响应的 tools 数组。校验与描述来自同一份模型。"""
        return [
            {
                "name": name,
                "description": tool.description,
                "inputSchema": {**tool.schema.model_json_schema(), "additionalProperties": False},
            }
            for name, tool in self._tools.items()
        ]

    def _emit(self, kind: str, **fields: Any) -> None:
        if self.recorder:
            self.recorder.emit(kind, **fields)

    async def call(self, name: str, arguments: dict, *, agent: str = "Researcher") -> ToolResult:
        """由调用方标明归属角色，模型参数不能改写 Trace 中的执行者。"""
        context = (
            self.recorder.span(name, agent, inputs=arguments, kind="tool")
            if self.recorder
            else nullcontext()
        )
        with context as span:
            result = await self._execute(name, arguments)
            if span:
                status = "degraded" if result.degraded else "ok"
                span.finish(
                    output=result.data,
                    error=result.error,
                    attempts=result.attempts,
                    retries=result.retries,
                    status=status if result.ok else "error",
                )
            return result

    async def _invoke(self, handler: Handler, params: BaseModel) -> dict:
        # 各次尝试使用独立参数，避免出错的处理器把脏数据留给下一次或回退函数。
        result = await asyncio.wait_for(handler(params.model_copy(deep=True)), self.timeout_s)
        if not isinstance(result, dict):
            raise TypeError("工具结果应为对象")
        return result

    async def _execute(self, name: str, arguments: dict) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(ok=False, error="unknown_tool")
        try:
            params = tool.schema.model_validate(arguments, extra="forbid")
        except ValueError:
            return ToolResult(ok=False, error="invalid_arguments")

        attempts = 0
        error = "circuit_open"
        while attempts <= self.retries:
            # 判定与占位之间没有 await，冷却结束后只有一个协程能取得探测资格。
            probe = tool.open_until is not None
            if tool.open_until is not None:
                if tool.probing or time.monotonic() < tool.open_until:
                    break
                tool.probing = True
                self._emit("circuit", tool=name, state="half_open")

            generation = tool.generation
            attempts += 1
            try:
                data = await self._invoke(tool.handler, params)
            except ValueError:
                # 例如除零或非法表达式。相同输入重试不会修复，也不应熔断其他请求。
                return ToolResult(
                    ok=False, error="domain_error", attempts=attempts, retries=attempts - 1
                )
            except Exception as exc:
                error = "timeout" if isinstance(exc, asyncio.TimeoutError) else "tool_error"
                blocked = isinstance(exc, ToolUnavailable)
                if blocked:
                    error = "unavailable"
                if generation != tool.generation:
                    break
                tool.failures += 1
                if blocked or probe or tool.failures >= self.failure_threshold:
                    tool.generation += 1
                    tool.open_until = math.inf if blocked else time.monotonic() + self.cooldown_s
                    self._emit("circuit", tool=name, state="open", error_type=type(exc).__name__)
                    break
                if attempts <= self.retries:
                    delay = self.backoff_s * 2 ** (attempts - 1)
                    self._emit(
                        "retry",
                        tool=name,
                        attempt=attempts + 1,
                        error_type=type(exc).__name__,
                        delay_ms=round(delay * 1000, 3),
                    )
                    await asyncio.sleep(delay)
            else:
                # 已经熔断后才返回的旧请求可以交付其结果，但不能提前复位新一轮熔断器。
                if generation == tool.generation:
                    tool.failures = 0
                    if probe:
                        tool.open_until = None
                        self._emit("circuit", tool=name, state="closed")
                return ToolResult(ok=True, data=data, attempts=attempts, retries=attempts - 1)
            finally:
                if probe:
                    tool.probing = False

        # 无论主路径重试耗尽还是被熔断，最多执行一次有时限的独立回退。
        retries = max(0, attempts - 1)
        if tool.fallback:
            try:
                data = await self._invoke(tool.fallback, params)
            except Exception:
                error = "fallback_failed"
            else:
                return ToolResult(
                    ok=True,
                    data=data,
                    retries=retries,
                    degraded=True,
                    error=error,
                    attempts=attempts,
                )
        return ToolResult(ok=False, error=error, attempts=attempts, retries=retries)
