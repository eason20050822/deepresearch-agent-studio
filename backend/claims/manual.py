"""只在内存中审校一组用户指定的原句。不访问网址，不调用模型，不写研究历史。"""

from __future__ import annotations

import re
from contextlib import closing
from datetime import date
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from backend.claims.atoms import atomize, parse_sentence
from backend.claims.engine import GraphResearchEngine
from backend.claims.falsifier import LIMIT, Falsifier
from backend.claims.graph import cited_passages, reconcile
from backend.claims.index import make_index
from backend.core.engine import ResearchEngine
from backend.models import Contract, Document, RunRequest
from backend.privacy import public_copy
from backend.rag import HybridIndex
from backend.storage import Repository


class SourceCard(Contract):
    source: str = Field(min_length=1, max_length=80, pattern=r"^[^\r\n]+$")
    text: str = Field(min_length=5, max_length=210)
    url: str = Field(default="", max_length=500)
    published_at: str = Field(default="未注明", max_length=20)

    @field_validator("published_at")
    @classmethod
    def publication_date(cls, value: str) -> str:
        if value != "未注明":
            if not re.fullmatch(r"\d{4}(?:-\d\d(?:-\d\d)?)?", value):
                raise ValueError("请提供年、年月或完整日期")
            date.fromisoformat(value + "-01" * (2 - value.count("-")))
        return value

    @field_validator("url")
    @classmethod
    def link(cls, value: str) -> str:
        if value:
            url = urlsplit(value)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username is not None
                or re.search(r'[\x00-\x20<>"\\]', value)
            ):
                raise ValueError("仅接受不带凭据的 HTTPS 来源链接")
        return value

    @field_validator("text")
    @classmethod
    def single_statement(cls, text: str) -> str:
        if not parse_sentence(text) or re.search(r"[\[\]\n\r]", text):
            raise ValueError("每卡一条完整记录，可以用分号增加同口径指标")
        return text


class ResearchPacket(Contract):
    question: str = Field(min_length=2, max_length=320)
    sources: list[SourceCard] = Field(min_length=1, max_length=48)

    def documents(self) -> list[Document]:
        result = []
        for i, c in enumerate(self.sources, 1):
            item = parse_sentence(c.text)[0]
            result.append(
                Document(
                    id=f"source{i}",
                    title=item.subject if item.book else f"证据卡 {i}",
                    source=c.source,
                    paragraphs=[c.text],
                    authority=1.0,
                    topic="bibliography" if item.book else "finding" if item.paper else "manual",
                    keywords=[item.subject],
                    url=c.url,
                    published_at=c.published_at,
                )
            )
        return result


class ReviewPacket(ResearchPacket):
    draft: str = Field(min_length=5, max_length=5000)

    @model_validator(mode="after")
    def citations(self) -> ReviewPacket:
        count = 0
        for line in self.draft.splitlines():
            if not line.strip():
                continue
            if not re.fullmatch(r"[^\[\]]+?(?:\[\d{1,3}\]\s*)+", line):
                raise ValueError("每行一句，末尾加索引角标")
            parts = list(cited_passages(line))
            if len(parts) != 1 or not parse_sentence(parts[0][0]):
                raise ValueError("无法原样拆出可核验的声明")
            count += len(parse_sentence(parts[0][0]))
        if not 1 <= count <= LIMIT:
            raise ValueError("请减少声明数")
        return self


async def research_packet(packet: ResearchPacket, *, real: bool = False) -> dict:
    """不读草稿，从规划开始。本地 API 永远离线，只有命令行显式 --real 可连接模型。"""
    with closing(Repository(":memory:")) as repo:
        engine = GraphResearchEngine(repo, make_index(packet.documents()))
        session = engine.prepare(
            RunRequest(
                question=packet.question,
                mode="real" if real else "offline",
                max_reflections=1,
                web=False,
            )
        )
        run = await engine.execute(session, raise_errors=True)
        return public_copy(
            {
                "question": run.question,
                "mode": run.mode,
                "outcome": run.outcome,
                "report": run.report,
                "graph": session.claim_graph,
                "refs": [c.chunk_id for c in run.citations],
                "usage": run.usage.model_dump(),
            }
        )


async def audit_packet(packet: ReviewPacket) -> dict:
    index = HybridIndex(packet.documents())
    lookup = dict(enumerate(index.chunks, 1))
    seen, seeds = {}, []
    for passage, numbers in cited_passages(packet.draft):
        readings = atomize(passage)
        for n in numbers:
            if n not in lookup:
                continue
            hit = lookup[n]
            seen[n] = hit
            approved = {r.atom.identity for r in readings}
            seeds.extend(r for r in atomize(hit.text, hit.chunk_id) if r.atom.identity in approved)
    with closing(Repository(":memory:")) as repo:
        session = ResearchEngine(repo, index).prepare(
            RunRequest(question=packet.question, mode="offline")
        )
        session.observe(list(seen.values()), task_id="declarations")
        hunt = await Falsifier().examine(session, seeds)
        final = reconcile(hunt, packet.draft, {n: h.chunk_id for n, h in seen.items()})
        return public_copy(
            {
                "question": packet.question,
                "outcome": final.outcome,
                "report": final.report,
                "graph": final.graph,
                "refs": [c.chunk_id for c in final.citations],
            }
        )
