"""从可审计的中文研究卡或 Writer 的原句中切出原子声明。

刻意只接受能无歧义拆开的句式。日期属于观测，不从网页发布时间填充。
解析失败是缺口，绝不把相似度当作蕴含概率。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from backend.models import Hit

_YEAR = r"(?:19|20)\d{2}"
_PERIOD = rf"{_YEAR}\s*年(?:度|第[一二三四1-4]季度|[上下]半年|(?:1[0-2]|0?[1-9])月)?"
_ARTICLE = r"\d{4}\.\d{4,5}"
# 一条记录可以有多个指标，只有分号后仍然是完整的“指标为值”才能继承前文条件。
_HEAD = re.compile(
    rf"(?P<subject>[^，,。；]{{1,80}}?)(?:在|于)?\s*(?P<period>{_PERIOD})"
    r"\s*[,，]\s*按(?P<scope>[^，,。；]{1,80}?)口径(?:统计|计算)?\s*[,，]\s*(?P<rest>.+)"
)
_REVERSE = re.compile(
    rf"(?P<period>{_PERIOD})\s*[,，]\s*(?P<subject>[^，,。；]{{1,80}}?)的"
    r"(?P<metric>[^，,（(。；]{1,50})[（(](?P<scope>[^）)]{1,80})[）)]\s*(?:为|是)(?P<value>.+)"
)
_ITEM = re.compile(r"(?P<metric>[^,，。；]{1,50}?)(?:为|达到|是)(?P<value>[^,，。；]{1,80})")
_NUMBER = re.compile(r"([+−-]?\d+(?:\.\d+)?)\s*([^\d\s.，,。；]*?(?:/[^\s.，,。；]*)?)")
_PAPER = re.compile(
    rf"(.{{1,80}}?)(?:的)?(?:项目书目|项目说明|仓库书目)(?:列出|给出|指向|引用)"
    rf"\s*(?:arXiv\s*[:：]?\s*)?({_ARTICLE})(?:v\d+)?",
    re.I,
)
_SPLIT = re.compile(r"[^。！？!?\n]+[。！？!?]?")
_ESCAPES = re.compile(r"\\([\\\x60*_\[\]<>|])")


def key(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def mentioned(term: str, text: str) -> bool:
    """英文型号保留词界，避免把型号 A2 和 A20、XA2 当同一主体。"""
    norm = unicodedata.normalize("NFKC", term).strip().casefold()
    if norm.isascii() and norm and norm[0].isalnum() and norm[-1].isalnum():
        return bool(
            re.search(
                r"(?<![a-z0-9])" + re.escape(norm) + r"(?![a-z0-9])",
                unicodedata.normalize("NFKC", text).casefold(),
            )
        )
    return bool(norm) and key(term) in key(text)


@dataclass(frozen=True)
class Atom:
    subject: str
    period: str
    metric: str
    value: str
    scope: str
    unit: str = ""

    @property
    def group(self) -> tuple[str, str]:
        return key(self.subject), key(self.metric)

    @property
    def identity(self) -> tuple:
        # 单位大小写敏感。GB 与 Gb 不可互换。编号保持字符串，不能作为十进制数。
        value = key(self.value)
        if not self.book and re.fullmatch(r"[+−-]?\d+(?:\.\d+)?", value):
            value = Decimal(value.replace("−", "-"))
        return (*self.group, key(self.period), key(self.scope), self.unit, value)

    @property
    def book(self) -> bool:
        return self.metric == "论文编号" and self.scope == "项目书目"

    @property
    def paper(self) -> str:
        found = re.fullmatch(rf"(?:论文|arxiv[:：]?)\s*({_ARTICLE})", self.subject, re.I)
        return found[1] if found else ""

    def sentence(self) -> str:
        if self.book:
            return f"{self.subject}的项目书目列出 arXiv:{self.value}。"
        quantity = " ".join(filter(None, (self.value, self.unit)))
        return f"{self.subject}在{self.period}，按{self.scope}口径，{self.metric}为{quantity}。"


@dataclass(frozen=True)
class Reading:
    atom: Atom
    quote: str
    ref: str


def _make(parts: dict) -> Atom | None:
    clean = {k: v.strip() for k, v in parts.items()}
    if not all(clean.values()) or re.search(
        r"并非|可能|预测|预计|不超过|大约|至少|至多", clean["value"]
    ):
        return None
    clean["period"] = key(clean["period"])
    if number := _NUMBER.fullmatch(clean["value"]):
        clean.update(value=number[1], unit=number[2])
    elif re.search(r"\d", clean["value"]):
        # 区间、约数或多个未经拆分的数字不能当单一读数。
        return None
    return Atom(**clean)


def parse_sentence(text: str) -> tuple[Atom, ...]:
    """整句匹配，避免从带否定、预测或并列条件的半句中抠出一个肯定断言。"""
    text = text.strip().removesuffix("。").strip()
    if not text or re.search(r"[！？!?]|并非|不是|未达到|不为|预计|预测|据称|可能|大约|是否", text):
        return ()
    if paper := _PAPER.fullmatch(text):
        return (Atom(paper[1].strip(), "未注明", "论文编号", paper[2], "项目书目"),)
    if reverse := _REVERSE.fullmatch(text):
        item = _make(reverse.groupdict())
        return (item,) if item else ()
    if not (head := _HEAD.fullmatch(text)):
        return ()
    pieces = head.groupdict()
    attributes = re.split(r"[；;]", pieces.pop("rest"))
    result = []
    for part in attributes:
        if not (pair := _ITEM.fullmatch(part.strip())):
            return ()
        atom = _make({**pieces, **pair.groupdict()})
        if not atom:
            return ()
        result.append(atom)
    return tuple(result)


def atomize(text: str, ref: str = "") -> list[Reading]:
    readings = []
    for sentence in _SPLIT.findall(_ESCAPES.sub(r"\1", text)):
        quote = sentence.strip()
        readings.extend(Reading(a, quote, ref) for a in parse_sentence(quote))
    return readings


def readings(hits: list[Hit]) -> list[Reading]:
    return [r for hit in hits for r in atomize(hit.text, hit.chunk_id)]


@dataclass(frozen=True)
class Intent:
    question: str
    period: str
    scope: str
    latest: bool
    cutoff: str
    universal: bool

    @classmethod
    def read(cls, question: str) -> Intent:
        dates = list(dict.fromkeys(key(s) for s in re.findall(_PERIOD, question)))
        scopes = {
            (first or second).strip()
            for first, second in re.findall(
                r"按([^，,？?。；]{1,80}?)口径|以([^，,？?。；]{1,80}?)为分母", question
            )
        }
        latest = bool(re.search(r"最新|最近一期|最后一期|截至|截止到", question))
        cutoff = (
            dates[0] if latest and len(dates) == 1 and re.search(r"截至|截止到", question) else ""
        )
        universal = bool(
            re.search(
                r"所有|一概|全部|每个|各个|各类|一律|无一例外|都能|都可|均可|都是|普遍|推广|外推|例外|反例",
                question,
            )
        )
        return cls(
            question,
            dates[0] if len(dates) == 1 and not latest else "",
            next(iter(scopes)) if len(scopes) == 1 else "",
            latest,
            cutoff,
            universal,
        )

    def relevant(self, atom: Atom, anchors: set[str]) -> bool:
        if atom.book:
            return mentioned(atom.subject, self.question)
        if atom.paper:
            return atom.paper in anchors
        return mentioned(atom.subject, self.question) and mentioned(atom.metric, self.question)
