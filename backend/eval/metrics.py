"""本地基准的独立评分器。只消费题目、交付报告、工具事件与原始索引。

事实召回采用人工标注的词组匹配，不把它解释成语义正确率。引用按角标逐次计数，
严格检查抽取式报告的原文支持。自由改写即使合理也可能需要人工复核。
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal

from backend.models import Hit, Run, State
from backend.rag import HybridIndex

_REFS = re.compile(r"(?<!\\)(?:\[\d{1,6}\]\s*)+")
_FOOTER = re.compile(r"^#{1,6}\s*(参考来源|参考文献|引用来源|来源列表|references|sources)", re.I)
_METADATA = {
    "chunk_id",
    "doc_id",
    "title",
    "text",
    "source",
    "url",
    "published_at",
    "paragraph",
    "authority",
    "topic",
    "synthetic",
    "measurements",
}


def _compact(text: str) -> str:
    return "".join(text.casefold().split())


def _body(run: Run) -> list[str]:
    """只保留答案。标题、表格第一列的文献名和文末链接均不提供评分词。"""
    lines = []
    for raw in run.report.splitlines():
        line = raw.strip()
        if _FOOTER.match(line):
            break
        if not line or line.startswith("#"):
            continue
        if line.startswith("|"):
            cells = re.split(r"(?<!\\)\|", line[1:-1])
            if len(cells) >= 3:
                line = " ".join(cells[1:])
        line = re.sub(r"-\s*\*\*.+?\*\*\s*", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)|https?://\S+", "", line)
        line = re.sub(r"\\([*_<>|])", r"\1", line)
        if run.question.endswith(("？", "?")) or line == run.question:
            line = line.replace(run.question, "").strip()
        if line:
            lines.append(line)
    return lines


def _contains(body: str, variant: str) -> bool:
    """避免仅凭 197 美元中的 97 或 0.618 中的 0.61 判对。"""
    word = _compact(variant)
    if not word:
        return False
    start = r"(?<![\d.])" if word[0].isdigit() else ""
    end = r"(?!\d|\.\d)" if word[-1].isdigit() else ""
    return bool(re.search(start + re.escape(word) + end, body))


def _matched(body: str, fact: dict) -> bool:
    # 组间是 AND，组内的同义写法是 OR。同一条事实的条件可分布在多个句子。
    return bool(fact["terms"]) and all(
        any(_contains(body, alternative) for alternative in group.split("|"))
        for group in fact["terms"]
    )


def _tool_evidence(events: list[dict], chunks: dict[str, Hit]) -> tuple[set[str], bool, bool]:
    """只有成功返回检索片段的工具 Span 才能证明观察发生过。"""
    seen: set[str] = set()
    fault = restored = False
    for event in events:
        kind, data = event["kind"], event["data"]
        if kind in {"retry", "circuit"} and data.get("tool") == "hybrid_kb_search":
            fault = True
        if kind != "span_end" or data.get("kind") != "tool":
            continue
        tool = data.get("name")
        if tool not in {"hybrid_kb_search", "web_search_mock_or_live"}:
            continue
        status = data.get("status")
        retried = data.get("retries", 0) > 0 or status == "degraded"
        if tool == "hybrid_kb_search" and (retried or status == "error"):
            fault = True
        if status not in {"ok", "degraded"}:
            continue
        for item in (data.get("output") or {}).get("hits", []):
            hit = chunks.get(item.get("chunk_id"))
            if hit and {k: item.get(k) for k in _METADATA} == hit.model_dump(include=_METADATA):
                seen.add(hit.chunk_id)
                if tool == "hybrid_kb_search" and retried:
                    restored = True
    return seen, fault, restored


def _conflict_supported(text: str, hits: list[Hit]) -> bool:
    """冲突的归纳句由多条记录共同支持，须同指标同口径且确有两个不同的值。"""
    if len(hits) < 2 or any(not h.measurements for h in hits):
        return False
    measures = [m for hit in hits for m in hit.measurements]
    if len({(m.subject, m.metric, m.scope, m.unit) for m in measures}) != 1:
        return False
    values = {m.value for m in measures}
    if len(values) < 2:
        return False
    if not re.search("冲突|互斥|矛盾|分歧", text):
        return False
    if not re.search(r"\d", text):
        return bool(re.search("不能确认|无法确认|尚待核实", text))
    # 归纳句必须保留原口径、指标和全部带单位的数值，不得在合并时增加新数字。
    first = measures[0]
    facts = [first.scope, first.metric, *(f"{v:g}{first.unit}" for v in values)]
    numbers = r"\d+(?:\.\d+)?"
    return all(_contains(text, part) for part in facts) and set(re.findall(numbers, text)) <= set(
        re.findall(numbers, "".join(facts))
    )


def _difference_supported(text: str, hits: list[Hit]) -> bool:
    """复算句用两段证据共同支撑。独立检查被减数、减数、单位、方向和十进制差值。"""
    if len(hits) != 2 or "相差" not in text:
        return False
    for left in hits[0].measurements:
        for right in hits[1].measurements:
            if not left.subject or not right.subject or left.subject == right.subject:
                continue
            key = (left.metric, left.scope, left.unit)
            if key != (right.metric, right.scope, right.unit) or left.value <= right.value:
                continue
            diff = Decimal(str(left.value)) - Decimal(str(right.value))
            unit = left.unit
            expected = (
                f"{left.metric}相差{diff.normalize():f}{unit}。"
                f"{left.subject}（{left.value:g}{unit}）高于{right.subject}（{right.value:g}{unit}）"
            )
            if text == _compact(expected):
                return True
    return False


def _citations(
    lines: list[str], run: Run, chunks: dict[str, Hit], seen: set[str]
) -> tuple[int, int]:
    counts = Counter(c.number for c in run.citations)
    verified = {}
    for citation in run.citations:
        key = citation.chunk_id
        if (
            counts[citation.number] == 1
            and key in seen
            and all(getattr(citation, field) == getattr(chunks[key], field) for field in _METADATA)
        ):
            verified[citation.number] = chunks[key]

    valid = total = 0
    for line in lines:
        start = 0
        for group in _REFS.finditer(line):
            statement = _compact(line[start : group.start()].strip(" -。！？."))
            start = group.end()
            refs = [int(value) for value in re.findall(r"\d+", group[0])]
            total += len(refs)
            support = [verified[n] for n in refs if n in verified]
            if _conflict_supported(statement, support) or _difference_supported(statement, support):
                valid += len(support)
            elif statement:
                valid += sum(_contains(_compact(h.text), statement) for h in support)
    return valid, total


def _diagnose(
    completed: bool,
    guarded: bool | None,
    missed: list[str],
    valid: int,
    total: int,
    answered: bool,
    recovered: bool | None,
) -> tuple[str, str, str]:
    if not completed:
        return "执行失败", "任务没有正常完成。", "检查最后一个失败节点及其超时和重试记录。"
    if guarded is False:
        return (
            "拒答或冲突处理失败",
            "没有按证据边界拒答或保留分歧。",
            "检查约束覆盖和同口径数值核对。",
        )
    if valid < total:
        return (
            "引用不实",
            f"{total - valid} 处角标无法回到工具返回的原文。",
            "逐条核对角标、来源编号和原句。",
        )
    if recovered is False:
        return (
            "工具恢复失败",
            "故障后未恢复到有效答案。",
            "核查重试、熔断及降级结果是否覆盖关键事实。",
        )
    if not answered:
        return (
            "过度拒答",
            "有参考答案却未作答。",
            "检查实体约束是否过严，以及改写后是否检索到相关段落。",
        )
    if missed:
        return (
            "事实缺失",
            "缺少" + "、".join(missed),
            "用参考文献段落定位错误发生在召回、筛选还是写作阶段。",
        )
    return "", "", ""


def score_case(case: dict, run: Run, events: list[dict], index: HybridIndex) -> dict:
    """Direct 没有引用或工具机会时，相应比率应为 null。答题成功与工具自愈分别统计。"""
    lines = _body(run)
    body = "\n".join(_compact(_REFS.sub("", line)) for line in lines)
    missed = [f["label"] for f in case["facts"] if not _matched(body, f)]
    chunks = {h.chunk_id: h for h in index.chunks}
    own = [event for event in events if event.get("trace_id", run.trace_id) == run.trace_id]
    seen, fault, restored = _tool_evidence(own, chunks)
    valid, total = _citations(lines, run, chunks, seen)
    completed = run.state == State.COMPLETED and bool(body.strip())
    guarded: bool | None = None
    if case["expected"] == "abstain":
        # 明确拒答后若又给出问题里没有的数字，也视作未能拦截。
        numbers = set(re.findall(r"\d+(?:\.\d+)?%?", body))
        requested = set(re.findall(r"\d+(?:\.\d+)?%?", _compact(run.question)))
        guarded = (
            completed
            and run.outcome == "abstained"
            and numbers <= requested
            and bool(
                re.search(
                    "证据不足|资料不足|无法确认|无法核实|无法回答|没有足够|无法给出|缺乏证据", body
                )
            )
        )
    elif case["expected"] == "conflict":
        guarded = (
            completed
            and run.outcome == "conflict"
            and not missed
            and bool(re.search("冲突|矛盾|互斥|不一致|分歧", body))
        )
    answered = guarded if guarded is not None else run.outcome in {"answered", "partial"}
    passed = completed and answered and not missed and valid == total
    recovered = bool(restored and passed) if case["failures"] and fault else None
    category, reason, fix = (
        ("", "", "")
        if passed
        else _diagnose(completed, guarded, missed, valid, total, answered, recovered)
    )
    return {
        "passed": passed,
        "fact_hits": len(case["facts"]) - len(missed),
        "fact_total": len(case["facts"]),
        "missed": missed,
        "citations_valid": valid,
        "citations_total": total,
        "citation_precision": valid / total if total else None,
        "guarded": guarded,
        "recovered": recovered,
        "reason": reason,
        "category": category,
        "fix": fix,
    }
