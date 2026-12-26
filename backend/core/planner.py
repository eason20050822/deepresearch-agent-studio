"""把宽泛问题转换为可编辑的依赖图。真实模型与离线规则共用 Plan 校验。"""

from __future__ import annotations

import re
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


_ANGLES = (
    (r"多智能体|主智能体|子智能体", "「{}」如何分配研究任务，最后由谁汇总证据？"),
    (r"深度研究|工作流|规划", "「{}」适合哪些问题，哪些环节会增加等待和调用成本？"),
    (r"并行|并发", "「{}」能同时处理哪些线索，怎样避免重复劳动？"),
    (r"引用|溯源|依据", "「{}」如何把报告里的论断定位到可复核的原文？"),
    (r"上下文|压缩|记忆", "「{}」保留哪些信息，如何检查关键信息有没有遗失？"),
    (r"BM25|关键词|稀疏|向量", "「{}」能召回哪类表达，容易漏掉哪些相关段落？"),
    (r"RRF|融合", "「{}」怎样合并不同检索通道，排名受什么参数影响？"),
    (r"重排|rerank", "「{}」如何筛选候选段落，额外开销是什么？"),
    (r"销量|交付|占比", "「{}」覆盖哪个地区、报告期与产品范围？"),
    (r"纠错|比特|表面码", "「{}」如何在实验中实现，哪些测量指标能检验效果？"),
    (r"带宽|显存|HBM|吞吐|推理$", "「{}」和实际服务速度有什么关系，哪些基准可用于验证？"),
)


def _inquiry(term: str, documents: list[Document]) -> str:
    """问题模板只定义检索角度。事实、数字与结论只能来自随后的工具调用。"""
    for pattern, template in _ANGLES:
        if re.search(pattern, term, re.I):
            return template.format(term)
    topics = {doc.topic for doc in documents if term in doc.keywords}
    if topics == {"ev"}:
        return f"「{term}」的原始公告列出了哪些数字，怎样界定统计口径？"
    if topics == {"chips"}:
        return f"「{term}」的标称规格如何，能直接用来推断实际性能吗？"
    return f"哪些一手资料阐明了「{term}」的机制和适用边界？"


def draft_plan(question: str, documents: list[Document]) -> Plan:
    """离线优先分拆多个具名对象，其次为单一议题分配事实和边界两个检索视角。"""
    subject = question.rstrip(" 。？?！!")
    terms = facets(question, documents)
    if len(terms) >= 2:
        # 名称相邻时按问句顺序展开。过多相近角度会重复拉取同一篇文档。
        focus = terms[:4]
        questions = [_inquiry(term, documents) for term in focus]
    else:
        focus = terms[0] if terms else subject
        questions = [question, f"有哪些独立来源能验证「{focus}」的机制或关键指标？"]
    tasks = [
        Subtask(id=f"q{i}", question=q, priority=min(i, 2)) for i, q in enumerate(questions, 1)
    ]
    tasks.append(
        Subtask(
            id=f"q{len(tasks) + 1}",
            question=f"交叉核对「{subject}」的证据，哪些结论仍缺少直接支持？",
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
