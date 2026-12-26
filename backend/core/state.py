"""把合法边作为数据，便于测试、检查和绘制状态图。"""

from backend.models import Plan, Run, State, Subtask, utc_now

TERMINAL = {State.COMPLETED, State.FAILED}
EDGES: dict[State, set[State]] = {
    State.IDLE: {State.PLANNING},
    State.PLANNING: {State.RESEARCHING},
    State.RESEARCHING: {State.CRITIC_REVIEW},
    State.CRITIC_REVIEW: {State.REFINING, State.SYNTHESIZING},
    State.REFINING: {State.RESEARCHING},
    State.SYNTHESIZING: {State.COMPLETED},
    State.COMPLETED: set(),
    State.FAILED: set(),
}


def transition(run: Run, target: State) -> None:
    """失败是所有运行中状态的公共出口。终态不可重入。"""
    current = run.state
    fail = current not in TERMINAL and target is State.FAILED
    if not fail and target not in EDGES[current]:
        raise ValueError(f"非法状态转换 {current.value} → {target.value}")
    if target is State.RESEARCHING and run.awaiting_approval:
        raise ValueError("大纲尚未获批")
    run.state = target
    run.updated_at = utc_now()


def ready_tasks(plan: Plan, completed: set[str]) -> list[Subtask]:
    """同一层并发，只有前置任务完成后才允许下游参与下一轮调度。"""
    ready = [
        item
        for item in plan.tasks
        if item.id not in completed and set(item.depends_on) <= completed
    ]
    return sorted(ready, key=lambda item: (item.priority, item.id))
