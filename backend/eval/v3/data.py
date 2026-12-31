"""分离公开输入与封存的裁决资料。固定接口先于新题集。"""

from __future__ import annotations

import itertools
import json
import random
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, TypeAdapter

from backend.claims.atoms import atomize, key, mentioned, parse_sentence
from backend.claims.engine import is_bibliographic
from backend.claims.index import make_index
from backend.eval.metrics import _compact
from backend.models import Contract, Document
from backend.rag import HybridIndex

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "backend/eval/blind_v3"
ARMS = ("A", "B", "C", "D")
FAMILIES = ("bibliography", "update", "scope", "exception")
ORDER_SEED = 713901
SCHEMA = 3
TAG = "v3-falsifier-freeze"


class Question(Contract):
    id: str = Field(pattern=r"^V\d\d$")
    question: str = Field(min_length=4, max_length=320)


def matches_terms(sentence: str, terms: list[str]) -> bool:
    """组间 AND，组内 OR。保留数字边界和负号，避免 +2% 误中 -2%。"""
    body = _compact(sentence).replace("−", "-")

    def contains(term: str) -> bool:
        word = _compact(term).replace("−", "-")
        if not word:
            return False
        start = r"(?<![\d.\-])" if word[0].isdigit() else ""
        end = r"(?!\d|\.\d)" if word[-1].isdigit() else ""
        return bool(re.search(start + re.escape(word) + end, body))

    return bool(terms) and all(any(contains(v) for v in item.split("|")) for item in terms)


class Fact(Contract):
    label: str = Field(min_length=1)
    terms: list[str] = Field(min_length=1)
    documents: list[str] = Field(min_length=1)
    counter: bool = False

    def matches(self, sentence: str) -> bool:
        # 多指标同句只继承共同的主体、期间和口径，数值不能从另一个指标借用。
        atoms = atomize(sentence)
        pieces = (
            [a.atom.sentence() for a in atoms] if len(atoms) > 1 else re.split(r"[；;]", sentence)
        )
        return any(
            matches_terms(s, self.terms) and not re.search(r"并非|不是|不为|未达到", s)
            for s in pieces
        )


class Gold(Contract):
    id: str
    family: Literal["bibliography", "update", "scope", "exception"]
    expected: Literal["answer", "conflict", "refuse"]
    facts: list[Fact]
    # 易被误当成主答案的旧值、其他分母或未经限定的断言。组内 AND，组间 OR。
    traps: list[list[str]] = Field(default_factory=list)
    rationale: str = Field(min_length=5)


class Locator(Contract):
    document: str
    locator: str = Field(min_length=2)
    # 可定位的一手来源。记录网页或论文原文中的短锚点，避免存储整页。
    anchor: str = Field(min_length=1)
    accessed: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    source_sha256: str = Field(default="", pattern=r"^(?:[a-f0-9]{64})?$")


def order_for(index: int) -> tuple[str, ...]:
    orders = list(itertools.permutations(ARMS))
    random.Random(ORDER_SEED).shuffle(orders)
    return orders[index]


def public_inputs(folder: Path = DATA) -> tuple[list[Question], HybridIndex]:
    questions = TypeAdapter(list[Question]).validate_json((folder / "questions.json").read_bytes())
    if [q.id for q in questions] != [f"V{i:02}" for i in range(1, 25)]:
        raise ValueError("需要按固定次序提供 V01 至 V24")
    previous = [
        *json.loads((ROOT / "backend/eval/dataset.json").read_bytes()),
        *json.loads((ROOT / "backend/eval/hop_challenge.json").read_bytes()),
    ]
    prior_questions = {key(c["question"]) for c in previous}
    new = {key(q.question) for q in questions}
    if len(new) != len(questions) or prior_questions & new:
        raise ValueError("题面重复或与已有评测相同")
    docs = TypeAdapter(list[Document]).validate_json((folder / "corpus.json").read_bytes())
    if len(docs) < 48:
        raise ValueError("独立文献卡不足")
    previous_docs = [
        *HybridIndex().documents,
        *TypeAdapter(list[Document]).validate_json(
            (ROOT / "backend/eval/hop_corpus.json").read_bytes()
        ),
    ]
    old = {key(p) for doc in previous_docs for p in doc.paragraphs}
    seen: set[str] = set()
    for doc in docs:
        link = urlsplit(doc.url)
        if (
            link.scheme != "https"
            or not link.hostname
            or link.username is not None
            or not doc.source
        ):
            raise ValueError("缺少一手来源")
        for p in doc.paragraphs:
            if key(p) in old | seen or len(p) > 210 or not parse_sentence(p):
                raise ValueError(f"{doc.id} 原句重复、过长或缺少可识别读数")
            seen.add(key(p))
    return questions, make_index(docs)


def gold_keys(folder: Path = DATA) -> dict[str, Gold]:
    keys = TypeAdapter(list[Gold]).validate_json((folder / "gold.json").read_bytes())
    if Counter(k.family for k in keys) != {f: 6 for f in FAMILIES}:
        raise ValueError("四类各六题")
    if sum(k.expected == "refuse" for k in keys) < 3:
        raise ValueError("应拒答题不得少于三题")
    return {k.id: k for k in keys}


def check_bridge(question: str, facts: list[Fact], index: HybridIndex) -> None:
    """只查两份材料的可连接性，不执行检索或根据召回难度挑题。"""
    docs = {d.id: d for d in index.documents}
    required = {doc for fact in facts for doc in fact.documents}
    books = [d for d in index.documents if d.id in required and d.topic == "bibliography"]
    findings = [d for d in index.documents if d.id in required and d.topic == "finding"]
    links = {
        a.value
        for d in books
        for p in d.paragraphs
        for a in parse_sentence(p)
        if a.book and mentioned(a.subject, question) and mentioned(d.title, question)
    }
    targets = {
        a.paper for d in findings for p in d.paragraphs for a in parse_sentence(p) if a.paper
    }
    if (
        len(links) != 1
        or links != targets
        or any(identifier in question for identifier in links)
        or len({docs[k].url for k in required}) != len(required)
        or len(facts) < 2
        or not any(all(docs[k].topic == "bibliography" for k in f.documents) for f in facts)
        or not any(all(docs[k].topic == "finding" for k in f.documents) for f in facts)
    ):
        raise ValueError("书目和论文必须独立，连接键唯一且不能出现在题面")


def validate_set(folder: Path = DATA) -> dict:
    """静态格式及标注可定位性检查，不执行研究策略，不用答案或通过率挑题。"""
    questions, index = public_inputs(folder)
    gold = gold_keys(folder)
    citations = TypeAdapter(list[Locator]).validate_json((folder / "sources.json").read_bytes())
    doc_ids = {doc.id for doc in index.documents}
    if Counter(s.document for s in citations) != {i: 1 for i in doc_ids}:
        raise ValueError("每份材料必须有可复核的原始出处与定位")
    for citation in citations:
        date.fromisoformat(citation.accessed)
    if len(gold) != 24 or set(gold) != {q.id for q in questions}:
        raise ValueError("标注与题面未一一对应")
    counter_count = 0
    for row in questions:
        item = gold[row.id]
        if (item.family == "bibliography") != is_bibliographic(row.question):
            raise ValueError("书目路由必须可以从问题文字识别")
        if (item.expected == "refuse") != (not item.facts):
            raise ValueError("拒答题不得预填答案，其他题必须标注事实")
        if any(not group or not all(group) for group in item.traps):
            raise ValueError("无效的诱导项")
        for group in item.traps:
            if not any(matches_terms(c.text, group) for c in index.chunks):
                raise ValueError(f"{item.id} 标注的诱导项不在语料中")
        if len({f.label for f in item.facts}) != len(item.facts):
            raise ValueError("重复的事实标签")
        for fact in item.facts:
            counter_count += int(fact.counter)
            if not all(fact.terms) or len(set(fact.documents)) != len(fact.documents):
                raise ValueError("空词组或重复来源")
            for ref in fact.documents:
                if not any(c.doc_id == ref and fact.matches(c.text) for c in index.chunks):
                    raise ValueError(f"{row.id} / {fact.label} 在 {ref} 找不到标注的事实")
        if item.family == "bibliography":
            check_bridge(row.question, item.facts, index)
    if counter_count < 12:
        raise ValueError("预标反证机会不足 12 条")
    return {
        "questions": len(questions),
        "documents": len(doc_ids),
        "counter_opportunities": counter_count,
        "refusals": sum(not c.facts for c in gold.values()),
    }
