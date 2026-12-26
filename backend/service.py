"""本机单进程任务管理。SQLite 存公开历史，内存只保留活跃协程与一次性审批令牌。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from backend.core.engine import ResearchEngine
from backend.core.state import TERMINAL
from backend.llm import LLMError
from backend.models import Plan, Run, RunRequest, State, utc_now
from backend.storage import Repository


@dataclass
class ActiveRun:
    task: asyncio.Task[Run]
    decision: asyncio.Future[Plan]


class RunManager:
    def __init__(
        self, repository: Repository, *, approval_timeout: float = 1800, stream_delay: float = 0.016
    ):
        self.repository = repository
        self.engine = ResearchEngine(repository)
        self.approval_timeout = approval_timeout
        self.stream_delay = stream_delay
        self.active: dict[str, ActiveRun] = {}

    def recover(self) -> None:
        """进程重启后无法复用模型密钥和 Future，保留中断前的轨迹，明确标为失败。"""
        for snapshot in self.repository.unfinished_runs():
            self._mark_interrupted(snapshot, "服务已重启，请重新发起研究")

    def _mark_interrupted(self, snapshot: dict, message: str) -> None:
        if State(snapshot["state"]) in TERMINAL:
            return
        timestamp = utc_now()
        trace_id = snapshot["trace_id"]
        if snapshot["state"] == State.SYNTHESIZING.value:
            # 进程异常退出时，最后的快照可能早于已推送的报告。只重建持久化过的内容。
            events = self.repository.events(trace_id)
            snapshot["report"] = "".join(
                e["data"]["text"] for e in events if e["kind"] == "report_delta"
            )
            for e in events:
                if e["kind"] == "sources":
                    snapshot["citations"] = e["data"]["citations"]
        snapshot.update(
            state=State.FAILED.value,
            outcome="failed",
            error=message,
            updated_at=timestamp,
            awaiting_approval=False,
        )
        self.repository.save_run(snapshot)
        self.repository.append_event(
            trace_id,
            {
                "kind": "done",
                "at": timestamp,
                "elapsed_ms": snapshot.get("duration_ms", 0),
                "data": {"state": "FAILED", "outcome": "failed", "error": message},
            },
        )

    def submit(self, request: RunRequest) -> Run:
        if len(self.active) >= 8:
            raise RuntimeError("并发任务已达上限，请稍后重试")
        session = self.engine.prepare(request)
        trace_id = session.run.trace_id
        decision = asyncio.get_running_loop().create_future()

        async def approve(_: Run) -> Plan:
            try:
                return await asyncio.wait_for(decision, self.approval_timeout)
            except asyncio.TimeoutError:
                raise LLMError("等待审批超时，请重新发起研究") from None

        task = asyncio.create_task(
            self.engine.execute(session, approve, stream_delay=self.stream_delay),
            name=f"research-{trace_id}",
        )
        self.active[trace_id] = ActiveRun(task, decision)

        def finished(done: asyncio.Task) -> None:
            self.active.pop(trace_id, None)
            if not decision.done():
                decision.cancel()
            # 在 enter coroutine 前被取消时，execute 的 finally 尚未建立。
            if done.cancelled() or done.exception():
                snapshot = self.repository.get_run(trace_id)
                if snapshot:
                    self._mark_interrupted(snapshot, "研究任务已中断")

        task.add_done_callback(finished)
        return session.run

    def approve(self, trace_id: str, plan: Plan) -> None:
        active = self.active.get(trace_id)
        snapshot = self.repository.get_run(trace_id)
        if (
            not active
            or active.decision.done()
            or not snapshot
            or not snapshot["awaiting_approval"]
        ):
            raise ValueError("当前任务没有待处理的审批")
        active.decision.set_result(plan)

    async def cancel(self, trace_id: str) -> None:
        active = self.active.get(trace_id)
        if active is None or active.task.done():
            raise ValueError("任务已经结束")
        active.task.cancel()
        await asyncio.gather(active.task, return_exceptions=True)

    async def shutdown(self) -> None:
        tasks = [item.task for item in self.active.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
