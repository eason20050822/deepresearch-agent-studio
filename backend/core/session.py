"""一次运行的可变对象集合。

每个任务独占模型配置、熔断器、上下文窗口及证据表。检索索引和 SQLite 连接
可以共享。这样并发任务不会相互消耗预算，或把另一用户的观察混进当前提示词。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from backend.llm import LLMClient
from backend.models import Claim, Hit, Run, RunRequest, utc_now
from backend.observability import TraceRecorder
from backend.rag import HybridIndex
from backend.storage import Repository

if TYPE_CHECKING:
    from backend.claims.falsifier import Hunt
    from backend.core.context import ContextWindow
    from backend.tools.registry import ToolRegistry


@dataclass
class Session:
    request: RunRequest
    run: Run
    repository: Repository
    index: HybridIndex
    trace: TraceRecorder
    model: LLMClient
    tools: ToolRegistry
    window: ContextWindow
    evidence: dict[str, Hit] = field(default_factory=dict)
    claims: list[Claim] = field(default_factory=list)
    preference: str = ""
    failed_tasks: set[str] = field(default_factory=set)
    calculations: list[dict] = field(default_factory=list)
    hunt: Hunt | None = None
    claim_graph: dict | None = None
    _pending: dict[str, list[list[Hit]]] = field(default_factory=dict, init=False)

    def save(self) -> None:
        """只持久化公开的 Run。连接配置和临时 API Key 不属于任务历史。"""
        self.run.updated_at = utc_now()
        self.repository.save_run(self.run.model_dump(mode="json"))

    async def ask(
        self, agent: str, payload: dict, offline: Callable[[], dict], system: str
    ) -> dict:
        """统一给模型决策记账。只记录结构化公开动作，不收集模型的内部推理。"""
        with self.trace.span("结构化决策", agent, payload, kind="llm") as span:
            reply = await self.model.complete(agent, payload, offline, system)
            usage = self.run.usage
            usage.prompt_tokens += reply.prompt_tokens
            usage.completion_tokens += reply.completion_tokens
            usage.cost_usd = round(usage.cost_usd + reply.cost_usd, 9)
            span.finish(
                output=reply.data,
                prompt_tokens=reply.prompt_tokens,
                completion_tokens=reply.completion_tokens,
                cost_usd=reply.cost_usd,
                estimated=reply.estimated,
            )
            self.trace.emit("usage", **usage.model_dump(), estimated=reply.estimated)
        return reply.data

    def observe(self, hits: list[Hit], *, task_id: str, deferred: bool = False) -> None:
        """先实时记录每个分支看到了什么。并行时暂存结果，不让快慢决定摘要取舍。"""
        batches = self._pending.setdefault(task_id, [])
        seen = {hit.chunk_id for batch in batches for hit in batch}
        fresh = [h for h in hits if h.chunk_id not in seen and h.chunk_id not in self.evidence]
        batches.append(fresh)
        self.trace.emit(
            "observation",
            task_id=task_id,
            chunk_ids=[hit.chunk_id for hit in hits],
            new_count=len(fresh),
        )
        if not deferred:
            self.merge_observations(task_id)

    def merge_observations(self, task_id: str) -> None:
        """层内按调度顺序、分支内按动作顺序合并。共享窗口只接纳未归档的片段。"""
        for batch in self._pending.pop(task_id, []):
            self._archive(batch, task_id)

    def _archive(self, hits: list[Hit], task_id: str) -> None:
        """摘要压缩不会破坏原文定位或后续的事实核验。"""
        new = []
        for hit in hits:
            if hit.chunk_id not in self.evidence:
                self.evidence[hit.chunk_id] = hit
                new.append(hit)
        if not new:
            return
        before = self.window.tokens
        count = self.window.compressions
        self.window.add(new)
        usage = self.run.usage
        usage.context_tokens = self.window.tokens
        usage.compressions = self.window.compressions
        if usage.compressions > count:
            self.trace.emit(
                "compression",
                task_id=task_id,
                before_tokens=before,
                added=len(new),
                after_tokens=usage.context_tokens,
                budget=usage.context_budget,
                count=usage.compressions,
                retained_ids=self.window.retained_ids,
                archived=len(self.evidence),
            )
        else:
            self.trace.emit("context", task_id=task_id, context_tokens=usage.context_tokens)
