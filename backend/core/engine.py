"""显式状态机驱动四个角色。HTTP 服务、静态样例录制和评测都走这里。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from backend.core.context import ContextWindow
from backend.core.critic import CriticAgent
from backend.core.planner import PlannerAgent
from backend.core.researcher import ResearcherAgent
from backend.core.session import Session
from backend.core.state import TERMINAL, ready_tasks, transition
from backend.core.writer import WriterAgent
from backend.llm import LLMClient, LLMConfig, LLMError
from backend.models import Claim, Plan, Review, Run, RunRequest, State, Subtask, Usage
from backend.observability import TraceRecorder
from backend.privacy import redact_text
from backend.rag import HybridIndex
from backend.storage import Repository
from backend.tools.catalog import build_registry

Approval = Callable[[Run], Awaitable[Plan]]


class ResearchEngine:
    def __init__(self, repository: Repository, index: HybridIndex | None = None):
        self.repository = repository
        self.index = index or HybridIndex()
        self.planner = PlannerAgent()
        self.researcher = ResearcherAgent()
        self.critic = CriticAgent()
        self.writer = WriterAgent()

    def prepare(
        self, request: RunRequest, *, client: LLMClient | None = None, failures: int = 0
    ) -> Session:
        """先保存 IDLE 再把任务交给协程，创建接口可以立即返回 trace_id。"""
        if client is None:
            config = (
                LLMConfig(mode="offline")
                if request.mode == "offline"
                else LLMConfig.from_env(
                    mode=None if request.mode == "auto" else request.mode,
                    base_url=request.base_url,
                    model=request.model,
                    api_key=request.api_key.get_secret_value() if request.api_key else None,
                )
            )
            client = LLMClient(config)
        run = Run(
            question=redact_text(request.question),
            mode=client.config.resolved_mode,
            hitl=request.hitl,
            usage=Usage(context_budget=request.context_budget),
        )
        trace = TraceRecorder(run.trace_id, self.repository)
        session = Session(
            request=request,
            run=run,
            repository=self.repository,
            index=self.index,
            trace=trace,
            model=client,
            window=ContextWindow(request.context_budget),
            tools=build_registry(
                self.index, self.repository, trace, web_enabled=request.web, failures=failures
            ),
        )
        session.save()
        trace.emit("state", state=run.state.value, question=run.question, mode=run.mode)
        return session

    @staticmethod
    def _advance(session: Session, state: State) -> None:
        previous = session.run.state
        transition(session.run, state)
        session.save()
        session.trace.emit(
            "state", previous=previous.value, state=state.value, reflections=session.run.reflections
        )

    async def _plan(self, session: Session, approve: Approval | None) -> Plan:
        self._advance(session, State.PLANNING)
        run = session.run
        with session.trace.span("拆解研究问题", "Planner", {"question": run.question}) as span:
            preference = await session.tools.call(
                "memory_read_write", {"action": "read", "key": "preference"}, agent="Planner"
            )
            session.preference = str(preference.data.get("value") or "")[:500]
            run.plan = await self.planner.plan(session)
            span.finish(output=run.plan.model_dump())
        run.awaiting_approval = run.hitl
        session.save()
        session.trace.emit("plan", plan=run.plan.model_dump(), awaiting_approval=run.hitl)
        if run.hitl:
            if approve is None:
                raise LLMError("该任务需要审批回调，请通过研究工作台启动")
            with session.trace.span("等待人工审批", "Human", kind="approval") as span:
                run.plan = await approve(run)
                run.awaiting_approval = False
                span.finish(output=run.plan.model_dump())
            session.save()
            session.trace.emit("approved", plan=run.plan.model_dump())
        return run.plan

    async def _one(self, session: Session, task: Subtask, correction: str) -> list[Claim]:
        title = "补充检索" if correction else "分支检索"
        with session.trace.span(f"{title} · {task.id}", "Researcher", task.model_dump()) as span:
            claims = await self.researcher.research(session, task, correction=correction)
            span.finish(output=[claim.model_dump() for claim in claims])
            return claims

    async def _research(self, session: Session, plan: Plan, *, refining: bool = False) -> None:
        self._advance(session, State.RESEARCHING)
        completed: set[str] = set()
        while len(completed) < len(plan.tasks):
            layer = ready_tasks(plan, completed)
            if not layer:
                raise RuntimeError("依赖图无可调度节点")
            session.trace.emit("batch", tasks=[task.id for task in layer], refining=refining)
            jobs = [
                asyncio.create_task(self._one(session, task, task.question if refining else ""))
                for task in layer
            ]
            try:
                # gather 保持输入顺序，网络回包先后不改变合并顺序。
                batches = await asyncio.gather(*jobs)
            except BaseException:
                # Python 3.10 的 gather 遇到首个异常不会自动取消其余任务。
                for job in jobs:
                    job.cancel()
                await asyncio.gather(*jobs, return_exceptions=True)
                raise
            seen = {c.chunk_id for c in session.claims}
            for task, claims in zip(layer, batches, strict=True):
                session.merge_observations(task.id)
                completed.add(task.id)
                for claim in claims:
                    if claim.chunk_id not in seen:
                        session.claims.append(claim)
                        seen.add(claim.chunk_id)

    async def _review(self, session: Session) -> Review:
        return await self._review_with(session, self.critic)

    async def _review_with(self, session: Session, critic: CriticAgent) -> Review:
        self._advance(session, State.CRITIC_REVIEW)
        inputs = {"claims": [c.model_dump() for c in session.claims]}
        with session.trace.span("核查证据与冲突", "Critic", inputs) as span:
            review = await critic.review(session)
            session.run.review = review
            span.finish(output=review.model_dump(), status="ok" if review.passed else "review")
        session.trace.emit("review", passed=review.passed, **review.model_dump())
        return review

    async def _loop(self, session: Session, plan: Plan) -> Review:
        """反思次数有上限，相同缺口且没有新增证据时提前结束。"""
        await self._research(session, plan)
        previous = None
        while True:
            review = await self._review(session)
            if review.passed or session.run.reflections >= session.request.max_reflections:
                return review
            queries = list(dict.fromkeys(f.query for f in review.feedback if f.query))
            signature = (tuple(queries), frozenset(session.evidence))
            if not queries or signature == previous:
                session.trace.emit("stop_refining", reason="重复缺口，未发现新证据")
                return review
            previous = signature
            session.run.reflections += 1
            self._advance(session, State.REFINING)
            tasks = [
                Subtask(
                    id=f"r{session.run.reflections}_{i}",
                    question=q[:400] if len(q) > 1 else session.run.question,
                )
                for i, q in enumerate(queries[:3], 1)
            ]
            session.trace.emit("refine", queries=queries[:3], round=session.run.reflections)
            await self._research(session, Plan(tasks=tasks), refining=True)

    async def _write(self, session: Session, review: Review, stream_delay: float) -> None:
        self._advance(session, State.SYNTHESIZING)
        run = session.run
        inputs = {"accepted": [c.chunk_id for c in review.accepted]}
        with session.trace.span("合成带引用的研报", "Writer", inputs) as span:
            await self.writer.write(session, review)
            session.trace.emit("sources", citations=[c.model_dump() for c in run.citations])
            # 先完成编号与核验再发送正文片段，前端收到第一条角标时就能定位证据。
            # 先整体脱敏，再分片。若中途取消，历史报告必须恰好等于已发送的内容。
            report, run.report = redact_text(run.report), ""
            for offset in range(0, len(report), 84):
                delta = session.trace.emit("report_delta", text=report[offset : offset + 84])
                run.report += delta["data"]["text"]
                if stream_delay:
                    await asyncio.sleep(stream_delay)
            span.finish(output={"report": run.report, "outcome": run.outcome})
        if run.outcome in {"answered", "partial"}:
            await session.tools.call(
                "memory_read_write",
                {
                    "action": "write",
                    "key": "research:" + run.trace_id,
                    "value": run.report.split("## 证据对照")[0][:800],
                },
                agent="Runtime",
            )

    async def execute(
        self,
        session: Session,
        approve: Approval | None = None,
        *,
        stream_delay: float = 0,
        raise_errors: bool = False,
    ) -> Run:
        run = session.run
        started = time.perf_counter()
        try:
            with session.trace.span(
                "深度研究", "Runtime", {"question": run.question}, "run"
            ) as span:
                plan = await self._plan(session, approve)
                review = await self._loop(session, plan)
                await self._write(session, review, stream_delay)
                span.finish(output={"outcome": run.outcome, "usage": run.usage.model_dump()})
            self._advance(session, State.COMPLETED)
        except asyncio.CancelledError:
            run.error = "任务已取消"
            raise
        except Exception as exc:
            run.error = str(exc) if isinstance(exc, LLMError) else "研究执行失败，请检查节点轨迹"
            session.trace.emit("error", message=run.error, error_type=type(exc).__name__)
            if raise_errors:
                raise
        finally:
            run.duration_ms = round(1000 * (time.perf_counter() - started), 3)
            run.awaiting_approval = False
            if run.state not in TERMINAL:
                run.outcome = "failed"
                self._advance(session, State.FAILED)
            session.save()
            session.trace.emit(
                "done",
                state=run.state.value,
                outcome=run.outcome,
                error=run.error,
                duration_ms=run.duration_ms,
                usage=run.usage.model_dump(),
            )
        return run

    async def run(self, request: RunRequest, **kwargs) -> Run:
        return await self.execute(self.prepare(request), **kwargs)
