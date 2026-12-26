"""离线模式的查询分析。只读关键词和用户输入，不接触评测标签或参考答案。"""

from __future__ import annotations

import re
from collections.abc import Iterable

from backend.models import Document, Hit
from backend.rag.text import STOP_WORDS

# 用于查出未覆盖的明确实体，例如用户指定的型号、年份、引号中的专名。
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9@^./_+-]*[A-Za-z0-9]|20\d\d(?=\s*年)")
_QUOTED = re.compile(r"[《“「\"]([^》”」\"]{2,48})[》”」\"]")
_MEASURE = re.compile(
    r"(?:版本|码距|批次|批量|温度|频率|样本量|置信度|规模|型号|尺寸|距离|通道数|层数)"
    r"\s*(?:=|为|是)?\s*\d+(?:\.\d+)?"
)
_PRIVATE = re.compile(r"本公司|本团队|本校|我司|我校|我院|我们(?:公司|团队|内部|自己的)|本人的?")
_COMMON = STOP_WORDS | {
    "ai",
    "llm",
    "llms",
    "agent",
    "agents",
    "vs",
    "top",
    "api",
    "do",
    "explain",
    "can",
    "did",
    "using",
    "are",
    "was",
    "please",
    "why",
    "would",
    "should",
}
_GENERIC = {"答案", "研究", "工具", "事实", "时间", "方法", "机制", "比较", "实验", "结论", "关键"}


def compact(text: str) -> str:
    return re.sub(r"[\s‐‑–—-]", "", text.casefold())


def normalize_periods(text: str) -> str:
    """将 Q4、第4季度、04 月等写法转成同一形式，避免把季度识别成产品型号。"""
    text = re.sub(
        r"(?<![a-zA-Z0-9])((?:19|20)\d{2})[-/](0?[1-9]|1[0-2])(?![\d/-]|\s*月)",
        r"\1年\2月",
        text,
    )
    text = re.sub(
        r"(?i)(?<![a-z])q([1-4])(?![a-z0-9])|第?\s*([1-4])\s*季度",
        lambda m: "第" + "一二三四"[int(m[1] or m[2]) - 1] + "季度",
        text,
    )
    return re.sub(r"(?<!\d)0?([1-9]|1[0-2])\s*月", r"\1月", text)


def arithmetic_only(question: str) -> str | None:
    """纯算式无需检索文献。带有行业上下文的混合问题仍交给研究流程。"""
    match = re.fullmatch(
        r"(?:请)?(?:帮我)?(?:计算|求值|复算|算式|算)?(?:一下)?[：: ]*"
        r"([\d.()+*/% -]+?)\s*(?:[=？?。]|是多少|等于多少)*",
        question.strip(),
    )
    if not match or not re.search(r"\d", match[1]) or not re.search(r"[-+*/%]", match[1]):
        return None
    return match[1].strip()


def unique_terms(candidates: Iterable[str]) -> list[str]:
    """按出现顺序去重，若「多智能体」已在列表就不再拆出「智能体」。"""
    terms = list(dict.fromkeys(candidates))
    return [term for term in terms if not any(term != other and term in other for other in terms)]


def facets(question: str, documents: list[Document]) -> list[str]:
    """只选原问题中真实出现的词作研究视角。关键词表来自文献元数据。"""
    lower = question.casefold()
    known = {term for doc in documents for term in doc.keywords if len(term) > 1}
    # 英文名称整词匹配，防止把 RAG 匹配到 storage。
    terms = [
        term
        for term in sorted(known)
        if term not in _GENERIC
        and (
            re.search(r"(?<![a-z0-9])" + re.escape(term.casefold()) + r"(?![a-z0-9])", lower)
            if term.isascii()
            else term.casefold() in lower
        )
    ]
    terms.sort(key=lambda term: (lower.index(term.casefold()), -len(term)))
    return unique_terms(terms)


def missing_entities(question: str, hits: list[Hit]) -> list[str]:
    """严格核对显式约束，年份须见于所述事实，网页的发布日期无法替代。"""
    all_text = compact(" ".join(f"{h.text} {h.title} {h.source}" for h in hits))
    # 专名、缩写和型号是强约束。英文问句里的普通词不应逐个要求逐字复现。
    english = not re.search("[一-鿿]", question)
    explicit = [
        token
        for token in _LATIN.findall(normalize_periods(question))
        if not english or token.isupper() or any(c.isdigit() or c.isupper() for c in token[1:])
    ]
    requested = explicit + _QUOTED.findall(question) + _PRIVATE.findall(question)
    missing = [
        term
        for term in dict.fromkeys(requested)
        if term.casefold() not in _COMMON and compact(term) not in all_text
    ]
    # 量纲和数值一起匹配。不能拿另一个码距、温度或批量下的实测数字冒充目标值。
    for label in _MEASURE.findall(question):
        target = re.sub("[=为是]", "", compact(label))
        if not re.search(re.escape(target) + r"(?!\d)", re.sub("[=为是]", "", all_text)):
            missing.append(label)
    return missing


def content_terms(text: str) -> set[str]:
    """独立于检索打分的正文覆盖检查，忽略问句中没有区分度的词。"""
    text = re.sub(
        r"如何|什么|哪些|为什么|以及|分别|请问|请给出|请列出|请分析|对比|比较|说明|分析|"
        r"指出|不同|问题|结论|多少|具体|是否|有关|介绍|前提|要求|正确|答案|证据|原文|"
        r"进行|简要|怎样|详细|一个|根据|研究|数据|必须|可以|解决|影响|有什么|存在|结合",
        " ",
        text.casefold(),
    )
    words = set(re.findall(r"[a-z][a-z0-9_.-]+|\d{2,}", text))
    for piece in re.findall(r"[\u4e00-\u9fff]+", text):
        words.update(piece[i : i + 2] for i in range(len(piece) - 1))
    return words - _COMMON


def relevance(question: str, hit: Hit) -> float:
    """同一篇文章不同段落要分开判断，正文匹配比标题匹配更重要。"""
    terms = content_terms(question)
    if not terms:
        return 0.0
    body = content_terms(hit.text)
    title = content_terms(hit.title)
    return (len(terms & body) + 0.25 * len((terms & title) - body)) / len(terms)
