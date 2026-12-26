"""用通过核验的片段组装 Markdown。编号在终稿阶段分配，正文和证据抽屉共用同一份映射。"""

from __future__ import annotations

import re

from pydantic import Field, ValidationError

from backend.core.intent import content_terms, relevance
from backend.core.session import Session
from backend.llm import LLMError
from backend.models import Citation, Contract, Hit, Review

_INSTRUCTIONS = (
    "为研究报告安排证据顺序，并给出精炼的中文摘要与结论。返回 "
    '{"order":["片段ID"],"summary":{"text":"一句话","refs":["片段ID"]},'
    '"conclusion":{"text":"一句话","refs":["片段ID"]}}。'
    "只能使用已核验原文，保留数字及口径，引用由系统编号。证据不足时省略相应字段。"
)


class Statement(Contract):
    text: str = Field(min_length=2, max_length=300)
    refs: list[str] = Field(min_length=1, max_length=4)


class Outline(Contract):
    order: list[str] = Field(default_factory=list, max_length=32)
    summary: Statement | None = None
    conclusion: Statement | None = None


def _safe(text: str) -> str:
    """把不可信标题和摘要当作纯文本，防止伪造角标、表格或 Markdown 图片。"""
    return re.sub(r"([\\\x60*_\[\]<>|])", r"\\\1", " ".join(text.split()))


def _split(text: str) -> tuple[str, str]:
    sentences = re.split(r"(?<=[。！？])", text.strip(), maxsplit=1)
    return _safe(sentences[0]), _safe(sentences[1]) if len(sentences) > 1 else ""


def _ordered(question: str, hits: list[Hit]) -> list[Hit]:
    """先覆盖不同的一手文献，再补充同文档其他段落。"""
    ranked = sorted(hits, key=lambda h: -relevance(question, h))
    distinct: dict[str, Hit] = {}
    for hit in ranked:
        distinct.setdefault(hit.doc_id, hit)
    first = list(distinct.values())
    return first + [h for h in ranked if h != distinct[h.doc_id]]


def _statement(note: Statement | None, citations: list[Citation]) -> str:
    """对可选的模型改写做保守检查。只能引用已知片段，出现新数字就回退到摘录。"""
    if not note:
        return ""
    by_id = {h.chunk_id: h for h in citations}
    if any(key not in by_id for key in note.refs):
        return ""
    supporting = " ".join(by_id[key].text for key in note.refs)
    numeric = r"\d+(?:\.\d+)?%?"
    if set(re.findall(numeric, note.text)) - set(re.findall(numeric, supporting)):
        return ""
    terms = content_terms(note.text)
    if not terms or len(terms & content_terms(supporting)) < 0.65 * len(terms):
        return ""
    refs = "".join(f"[{by_id[key].number}]" for key in dict.fromkeys(note.refs))
    return _safe(note.text) + refs


def _source_list(citations: list[Citation]) -> str:
    lines = []
    for c in citations:
        link = _safe(c.source)
        if c.url.startswith(("https://", "http://")):
            link = f"[{link}](<{c.url}>)"
        lines.append(
            f"- [{c.number}] {link} · {c.published_at} · {_safe(c.title)}，第 {c.paragraph} 段"
        )
    return "\n".join(lines)


def _table(citations: list[Citation]) -> str:
    lines = ["| 研究视角 | 核验结果 | 证据 |", "| --- | --- | --- |"]
    for c in citations:
        first, _ = _split(c.text)
        lines.append(f"| {_safe(c.title)} | {first} | [{c.number}] |")
    return "\n".join(lines)


def _body(review: Review, citations: list[Citation], outline: Outline) -> list[str]:
    conflict = [f for f in review.feedback if f.issue == "conflict"]
    if conflict:
        refs = "".join(f"[{c.number}]" for c in citations)
        return [
            "## 执行摘要",
            "来源冲突，暂不能确认唯一数值。" + refs,
            "## 同口径记录",
            _table(citations),
            "## 结论与局限",
            " ".join(_safe(f.reason) for f in conflict) + refs,
            "以上为教学模拟记录。复核原始明细、时间窗口与统计方法后再作判断。",
        ]
    if review.calculation_verified:
        return ["## 执行摘要", "数值已由受限计算器复算。以下结果只取决于给定算式。"]
    if not citations:
        reasons = " ".join(_safe(f.reason) for f in review.feedback[:3])
        return [
            "## 执行摘要",
            "证据不足，暂时无法给出可核验的答案。",
            "## 结论与局限",
            reasons or "没有找到足以支撑结论的原始段落。",
            "建议补充具体对象、年份或一手资料。资料中没有答案，不能据此断言事实不存在。",
        ]

    summary = _statement(outline.summary, citations)
    if not summary:
        summary = "".join(f"{_split(c.text)[0]}[{c.number}]" for c in citations[:2])

    insights = []
    for c in citations:
        _, rest = _split(c.text)
        if rest:
            insights.append(f"- **{_safe(c.title)}**　{rest}[{c.number}]")
    conclusion = _statement(outline.conclusion, citations)
    if not conclusion:
        conclusion = "\n".join(insights[:2]) if insights else summary
        insights = insights[2:]
    parts = ["## 执行摘要", summary, "## 证据对照", _table(citations)]
    if insights:
        parts.extend(["## 补充分析", "\n".join(insights)])
    parts.extend(["## 结论与局限", conclusion])
    if review.feedback:
        parts.append("尚待核实的部分包括" + " ".join(_safe(f.reason) for f in review.feedback[:3]))
    else:
        parts.append(
            "结论仅覆盖下列资料的实验条件与发布时点。跨来源比较时，应核对指标定义、样本范围和统计口径。"
        )
    return parts


class WriterAgent:
    async def write(self, session: Session, review: Review) -> None:
        run = session.run
        conflicts = [f for f in review.feedback if f.issue == "conflict"]
        if conflicts:
            # 争议记录作为相互冲突的观察列出，不能当成已证实的单一结论。
            ids = dict.fromkeys(key for f in conflicts for key in f.chunk_ids)
            hits = [session.evidence[key] for key in ids]
            run.outcome = "conflict"
        else:
            hits = _ordered(run.question, [session.evidence[c.chunk_id] for c in review.accepted])
            run.outcome = ("partial" if review.feedback else "answered") if hits else "abstained"
            if review.calculation_verified:
                run.outcome = "answered"

        evidence = {h.chunk_id: h for h in hits}
        payload = {
            "question": run.question,
            "constraints": session.preference,
            "outcome": run.outcome,
            "evidence": [{"id": h.chunk_id, "text": h.text} for h in hits],
        }
        raw = await session.ask("Writer", payload, lambda: {"order": list(evidence)}, _INSTRUCTIONS)
        try:
            outline = Outline.model_validate(raw)
        except ValidationError:
            raise LLMError("写作节点未返回有效的报告结构") from None
        # 即使模型遗漏或编造了编号，最终也只能重排已有证据，不能添加不存在的来源。
        ordered = dict.fromkeys(key for key in outline.order if key in evidence)
        ordered.update(dict.fromkeys(evidence))
        run.citations = [
            Citation(number=i, **evidence[key].model_dump()) for i, key in enumerate(ordered, 1)
        ]
        sections = [f"# {_safe(run.question)}", *_body(review, run.citations, outline)]
        if session.calculations:
            sections.extend(
                [
                    "## 算术复核",
                    "\n".join(
                        f"- `{row['expression']}` = **{row['result']}**"
                        for row in session.calculations
                    ),
                ]
            )
        if run.citations:
            sections.extend(["## 参考来源", _source_list(run.citations)])
        run.report = "\n\n".join(sections)
