"""把宽泛问题转换为可编辑的依赖图。真实模型与离线规则共用 Plan 校验。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import ValidationError

from backend.core.intent import facets
from backend.llm import LLMError
from backend.models import Document, Plan, Subtask

if TYPE_CHECKING:
    from backend.core.session import Session

_INSTRUCTIONS = (
    '将用户研究问题拆为 3 至 6 个可单独检索的子问题。仅返回 {"tasks":'
    '[{"id":"q1","question":"具体问题","priority":1,"depends_on":[]}]}。'
    "使用短 ID，优先级 1 最高、5 最低，依赖项仅含已有 ID，不允许环。"
    "至少两项可以同时启动。覆盖核心事实、对比角度和局限，不预设答案。"
)


def draft_plan(question: str, documents: list[Document]) -> Plan:
    """离线优先分拆多个具名对象，其次为单一议题分配事实和边界两个检索视角。"""
    subject = question.rstrip(" 。？?！!")
    terms = facets(question, documents)
    if len(terms) >= 2:
        # 名称相邻时按问句顺序展开。过多相近角度会重复拉取同一篇文档。
        focus = terms[:4]
        questions = [f"与「{term}」有关的核心事实与适用条件是什么？" for term in focus]
    else:
        focus = terms[0] if terms else subject
        questions = [question, f"有哪些独立来源能验证「{focus}」的机制或关键指标？"]
    tasks = [
        Subtask(id=f"q{i}", question=q, priority=min(i, 2)) for i, q in enumerate(questions, 1)
    ]
    tasks.append(
        Subtask(
            id=f"q{len(tasks) + 1}",
            question=f"交叉核对「{subject}」的证据，说明口径差异与局限。",
            priority=3,
            depends_on=[t.id for t in tasks],
        )
    )
    return Plan(tasks=tasks)


class PlannerAgent:
    async def plan(self, session: Session) -> Plan:
        question = session.run.question
        data = await session.ask(
            "Planner",
            {"question": question, "preference": session.preference},
            lambda: draft_plan(question, session.index.documents).model_dump(),
            _INSTRUCTIONS,
        )
        try:
            plan = Plan.model_validate(data)
            if len(plan.tasks) < 3 or sum(not task.depends_on for task in plan.tasks) < 2:
                raise ValueError
            return plan
        except (ValidationError, ValueError):
            raise LLMError("规划结果缺少可并行的子任务，或依赖图无效") from None
