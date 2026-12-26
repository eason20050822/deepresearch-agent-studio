"""四个可发现的工具。网络权限、数据库与故障注入均由宿主绑定，不能由模型指定。"""

from __future__ import annotations

import asyncio
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from backend.models import Contract
from backend.observability import TraceRecorder
from backend.rag import HybridIndex
from backend.storage import Repository
from backend.tools.calc import safe_calc
from backend.tools.registry import ToolRegistry
from backend.tools.web import live_search


class Search(Contract):
    query: str = Field(min_length=1, max_length=600, description="检索词或自然语言子问题")
    top_k: int = Field(default=5, ge=1, le=12, strict=True, description="最多返回的证据段数")
    mode: Literal["bm25", "vector", "rrf", "hybrid"] = "hybrid"


class WebSearch(Contract):
    query: str = Field(min_length=1, max_length=600)
    top_k: int = Field(default=4, ge=1, le=8, strict=True)


class Calculate(Contract):
    expression: str = Field(
        min_length=1, max_length=180, description="仅含数字和算术运算符的表达式"
    )


class Memory(Contract):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {"properties": {"action": {"const": "write"}}},
            "then": {
                "required": ["value"],
                "properties": {"value": {"type": "string", "minLength": 1}},
            },
        }
    )
    action: Literal["read", "write"]
    key: str = Field(min_length=1, max_length=100)
    value: str | None = Field(default=None, min_length=1, max_length=3000)

    @model_validator(mode="after")
    def check_write(self) -> Memory:
        if self.action == "write" and not self.value:
            raise ValueError("写入记忆需要非空内容")
        return self


def build_registry(
    index: HybridIndex,
    repository: Repository,
    recorder: TraceRecorder | None = None,
    *,
    web_enabled: bool = False,
    failures: int = 0,
    retries: int = 2,
) -> ToolRegistry:
    """失败注入只供基准和单测使用。真实请求与工具 JSON Schema 都不暴露该入口。"""
    registry = ToolRegistry(recorder, retries=retries)
    remaining = failures

    async def local(args: Search) -> dict:
        nonlocal remaining
        if remaining:
            remaining -= 1
            raise ConnectionError("injected transient retrieval failure")
        # 让出事件循环，SQLite 短事务由 Repository 自身保护。
        hits = await asyncio.to_thread(index.search, args.query, args.top_k, args.mode)
        return {"hits": [h.model_dump() for h in hits], "via": args.mode}

    async def local_fallback(args: Search | WebSearch) -> dict:
        hits = await asyncio.to_thread(index.search, args.query, args.top_k, "bm25")
        return {"hits": [h.model_dump() for h in hits], "via": "local_fallback"}

    async def web(args: WebSearch) -> dict:
        if not web_enabled:
            return await local_fallback(args)
        hits = await live_search(args.query, args.top_k)
        if not hits:
            raise ConnectionError("no web results")
        return {"hits": [h.model_dump() for h in hits], "via": "web"}

    async def calc(args: Calculate) -> dict:
        return {"result": safe_calc(args.expression)}

    async def memory(args: Memory) -> dict:
        if args.action == "write":
            assert args.value
            repository.put_memory(args.key, args.value)
        return {"key": args.key, "value": repository.get_memory(args.key)}

    registry.register(
        "hybrid_kb_search",
        "检索本地研究卡，返回原文、段落编号、出处及稀疏和向量分数。",
        Search,
        local,
        local_fallback,
    )
    registry.register(
        "web_search_mock_or_live",
        "获准时检索公开网页。未联网或服务故障时回退本机 BM25。",
        WebSearch,
        web,
        local_fallback,
    )
    registry.register(
        "python_safe_calc",
        "解析受限 AST 计算数值，不处理变量、函数调用、属性和文件。",
        Calculate,
        calc,
    )
    registry.register(
        "memory_read_write",
        "在本机 SQLite 中按键保存或读取用户偏好与研究摘要。",
        Memory,
        memory,
    )
    return registry
