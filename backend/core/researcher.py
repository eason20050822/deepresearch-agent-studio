"""有界 ReAct 研究者。只让模型选择动作和证据编号，执行权限始终由宿主掌握。"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, ValidationError

from backend.core.context import ContextWindow
from backend.core.intent import arithmetic_only, compact, content_terms, relevance
from backend.core.session import Session
from backend.llm import LLMError
from backend.models import Claim, Contract, Hit, Subtask

_KB = "hybrid_kb_search"
_WEB = "web_search_mock_or_live"
_CALC = "python_safe_calc"
_INSTRUCTIONS = (
    '从允许的工具中选择一步，返回 {"action":"hybrid_kb_search","query":"检索词"}、'
    '{"action":"web_search_mock_or_live","query":"检索词"} 或 '
    '{"action":"python_safe_calc","query":"纯算术表达式"}。'
    '有可信证据时返回 {"action":"finish","chunk_ids":["证据编号"]}，最多选三项。'
    "必须先取证。仅选与问题相关且已观察到的段落，没有证据时给出空数组。"
    "不要输出思维过程。"
)


class Decision(Contract):
    action: Literal["hybrid_kb_search", "web_search_mock_or_live", "python_safe_calc", "finish"]
    query: str = Field(default="", max_length=600)
    chunk_ids: list[str] = Field(default_factory=list, max_length=3)


def _focus(task: Subtask) -> str:
    match = re.search("「([^」]+)」", task.question)
    return match[1] if match else task.question


def _expression(question: str) -> str | None:
    """只提取用户明确写出的算式。运算符白名单与资源上限仍由 AST 工具独立检查。"""
    candidate = re.search(r"(?<![A-Za-z0-9])([\d.() ]+[+*/-][\d.()+*/% -]+)", question)
    if candidate:
        expression = candidate[1].strip()
        # “2024-2026 年”“2026-03”以及产品名中的连字符均非显式运算意图。
        if re.fullmatch(r"(?:19|20)\d\d(?:[-/]\d{1,4}){1,2}", expression):
            return None
        if re.search(r"\d", expression) and (
            re.search(r"计算|算式|求值|复算|增幅|增长率", question)
            or expression == question.strip(" ？?=")
        ):
            return expression
    return None


def _select(hits: list[Hit], focus: str, question: str, *, limit: int) -> list[Hit]:
    """合并多轮 Observation，不混用不同检索通道的原始分数。"""
    candidates = []
    for position, hit in enumerate(hits):
        direct = relevance(focus, hit)
        original = relevance(question, hit)
        verbatim = float(compact(focus) in compact(hit.text))
        # 主题一致性不足时不强行选满。允许跨语言概念召回留给 Critic 复核。
        alias = any(term.startswith("~") for term in hit.matched_terms)
        if max(direct, original) == 0 and not alias and not verbatim:
            continue
        score = 0.44 * direct + 0.36 * original + 0.14 * verbatim + 0.06 / (position + 1)
        if hit.measurements:
            score += 0.20
        candidates.append((score, hit))
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    if not candidates:
        return []
    floor = max(candidates[0][0] * 0.32, 0.036)
    return [hit for score, hit in candidates if score >= floor][:limit]


class ResearcherAgent:
    MAX_ACTIONS = 3

    def __init__(self, *, pin_refine: bool = False):
        self.pin_refine = pin_refine

    async def research(
        self, session: Session, task: Subtask, *, correction: str = "", single: bool = False
    ) -> list[Claim]:
        """任务间并行，单个子任务内顺序观察。失败时保留可供复查的已知证据。"""
        focus = correction or _focus(task)
        question = session.run.question
        originals = {c.chunk_id for c in session.claims if c.task_id in task.depends_on}
        collected: dict[str, Hit] = {}
        used: list[str] = []
        local_window = ContextWindow(session.run.usage.context_budget)
        allowed = [_KB, _CALC] + ([_WEB] if session.request.web or correction else [])
        pure = arithmetic_only(question)
        expression = pure or _expression(question)
        selected: list[Hit] = []
        for step in range(self.MAX_ACTIONS + 1):
            chosen = _select(list(collected.values()), focus, question, limit=3 if single else 2)

            def offline(chosen: list[Hit] = chosen) -> dict:
                if pure:
                    if not used and (single or task.id == session.run.plan.tasks[0].id):
                        return {"action": _CALC, "query": pure}
                    return {"action": "finish"}
                if not used:
                    return {"action": _KB, "query": focus}
                if expression and _CALC not in used and (single or task.id == "q1"):
                    return {"action": _CALC, "query": expression}
                if _WEB in allowed and _WEB not in used:
                    return {"action": _WEB, "query": focus}
                if len(used) == 1 and (not chosen or task.depends_on):
                    # 首轮空结果或交叉核验，改写检索词并切换召回方式。
                    terms = sorted(content_terms(focus), key=lambda term: (-len(term), term))
                    return {"action": _KB, "query": " ".join(terms[:15]) or focus}
                return {"action": "finish", "chunk_ids": [h.chunk_id for h in chosen]}

            if step == self.MAX_ACTIONS:
                selected = chosen
                break
            payload = {
                "question": question,
                "task": task.question,
                "correction": correction,
                "dependencies": sorted(originals),
                "allowed": allowed,
                "used": list(used),
                "observations": local_window.render(),
            }
            if self.pin_refine and correction and not used:
                # 消融组的首个补查动作已由审核阶段决定。直接调工具，不让模型复述查询。
                decision = Decision(action=_KB, query=correction)
                session.trace.emit("pinned_query", task_id=task.id, query=correction)
            else:
                raw = await session.ask("Researcher", payload, offline, _INSTRUCTIONS)
                try:
                    decision = Decision.model_validate(raw)
                except ValidationError:
                    raise LLMError("研究节点返回了不符合约定的工具动作") from None
            if decision.action == "finish":
                selected = [
                    collected[i] for i in dict.fromkeys(decision.chunk_ids) if i in collected
                ]
                break
            if decision.action not in allowed or not decision.query:
                raise LLMError("研究节点请求了未启用的工具或空参数")

            action = decision.action
            session.trace.emit(
                "thought",
                task_id=task.id,
                step=step + 1,
                summary={
                    _KB: "在原始资料中定位可引用段落" if not used else "改写查询，核对其他召回结果",
                    _WEB: "补查独立来源，并保留可复核的出处",
                    _CALC: "用受限数值计算器复算表达式",
                }[action],
                action=action,
            )
            if action == _CALC:
                args = {"expression": decision.query}
            else:
                args = {"query": decision.query, "top_k": 5}
                if action == _KB:
                    args["mode"] = "vector" if used or correction else "hybrid"
            result = await session.tools.call(action, args)
            used.append(action)
            if not result.ok:
                session.failed_tasks.add(task.id)
                session.trace.emit("tool_error", task_id=task.id, tool=action, error=result.error)
                continue
            if action == _CALC:
                session.calculations.append({**args, **result.data})
                session.trace.emit("calculation", **args, **result.data)
                continue
            hits = [Hit.model_validate(item) for item in result.data.get("hits", [])]
            if hits:
                session.failed_tasks.discard(task.id)
            collected.update((hit.chunk_id, hit) for hit in hits)
            local_window.add(hits)
            session.observe(hits, task_id=task.id, deferred=not single)
        # 抽取式起草能让核查器逐字复核。模型不能构造来源标题、日期或 URL。
        return [Claim(text=h.text, chunk_id=h.chunk_id, task_id=task.id) for h in selected]
