"""项目书目 → 作者实测记录。只读已观察并被研究者提名的原句。"""

from __future__ import annotations

import re

from backend.core.critic import is_grounded
from backend.core.intent import compact
from backend.core.session import Session
from backend.models import Claim, Feedback, Review

_IDENTIFIER = re.compile(r"(?<![\d.])\d{4}\.\d{4,5}(?![\d.])")


def check_paper_chain(session: Session) -> Review:
    """在一条受信书目与一份独立的定量摘要之间做证据连接。

    项目名来自书目标题，连接键只从引文原句抽取。无书目时不能凭空猜编号，
    也不把只有编号的空记录、无关论文或同一来源的重复摘录当作第二份证据。
    """
    question = session.run.question
    links: list[tuple[Claim, str]] = []
    findings: dict[str, list[Claim]] = {}
    review = Review()
    for claim in session.claims:
        hit = session.evidence.get(claim.chunk_id)
        if not is_grounded(claim, hit) or hit is None:
            review.feedback.append(
                Feedback(
                    issue="unsupported",
                    task_id=claim.task_id,
                    chunk_ids=[claim.chunk_id],
                    reason="引文缺少同一观察中的原句支持。",
                    query=question,
                )
            )
            continue
        identifiers = set(_IDENTIFIER.findall(claim.text))
        if len(identifiers) != 1:
            continue
        identifier = identifiers.pop()
        if hit.topic == "bibliography" and compact(hit.title) in compact(question):
            links.append((claim, identifier))
        if hit.topic == "finding" and re.search(r"\d", _IDENTIFIER.sub("", claim.text)):
            findings.setdefault(identifier, []).append(claim)

    if not links:
        review.feedback.append(
            Feedback(issue="gap", reason="缺少该项目书目中的论文编号。", query=question)
        )
    for link, identifier in links:
        review.accepted.append(link)
        origin = session.evidence[link.chunk_id]
        linked = [
            claim
            for claim in findings.get(identifier, [])
            if session.evidence[claim.chunk_id].doc_id != origin.doc_id
            and session.evidence[claim.chunk_id].url != origin.url
        ]
        if linked:
            review.accepted.extend(linked)
        else:
            review.feedback.append(
                Feedback(
                    issue="gap",
                    task_id=link.task_id,
                    chunk_ids=[link.chunk_id],
                    reason=f"书目只给出 {identifier}，缺少同编号论文的定量结果。",
                    query=identifier,
                )
            )
    return review
