"""状态图和审批大纲本身的约束。"""

import pytest
from pydantic import ValidationError

from backend.core.state import EDGES, TERMINAL, ready_tasks, transition
from backend.models import Plan, Run, State, Subtask


@pytest.mark.parametrize("initial", list(State))
def test_only_legal_edges(initial):
    for target in State:
        run = Run(question="测试状态", mode="offline", state=initial)
        allowed = target in EDGES[initial] or (target == State.FAILED and initial not in TERMINAL)
        if allowed:
            transition(run, target)
            assert run.state == target
        else:
            with pytest.raises(ValueError):
                transition(run, target)
            assert run.state == initial


def test_planning_approval_and_parallel_layers():
    run = Run(question="接口测试", mode="offline", state=State.PLANNING, awaiting_approval=True)
    with pytest.raises(ValueError, match="尚未获批"):
        transition(run, State.RESEARCHING)
    plan = Plan(
        tasks=[
            Subtask(id="a", question="检索主张"),
            Subtask(id="b", question="检索边界", priority=1),
            Subtask(id="c", question="对比来源", depends_on=["a", "b"]),
        ]
    )
    assert [t.id for t in ready_tasks(plan, set())] == ["b", "a"]
    assert [t.id for t in ready_tasks(plan, {"a", "b"})] == ["c"]


@pytest.mark.parametrize(
    "ids,deps",
    [
        (["a", "a"], [[], []]),
        (["a", "b"], [["b"], ["a"]]),
        (["a", "b"], [["c"], []]),
        (["a", "b"], [["b", "b"], []]),
    ],
)
def test_invalid_plan(ids, deps):
    with pytest.raises(ValidationError):
        Plan(
            tasks=[
                Subtask(id=k, question="子问题", depends_on=d)
                for k, d in zip(ids, deps, strict=True)
            ]
        )
