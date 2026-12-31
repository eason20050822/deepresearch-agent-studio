"""把 Writer 真正提交的句子与观察池连接。图是最终报告的生成依据，也可逐边回查。"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass

from backend.claims.atoms import Atom, Reading, atomize, parse_sentence, readings
from backend.claims.cover import minimum_cover
from backend.claims.falsifier import Hunt
from backend.claims.resolve import Decision, relation, resolve
from backend.core.writer import _safe, _source_list
from backend.models import Citation, Hit

_REFS = re.compile(r"(?<!\\)(?:\[\d{1,6}\]\s*)+")
_REASONS = {
    "SUPPORTS": "观测期、口径、单位与取值相同",
    "CONTRADICTS": "同一条件下出现另一取值",
    "SCOPE_MISMATCH": "适用范围、时间窗口或单位不一致",
    "OUTDATED": "观测期早于所核对的时期",
}


def cited_passages(report: str) -> Iterator[tuple[str, list[int]]]:
    """只读正文。文献目录、问题标题和对照表标题不能成为已交付的事实。"""
    for raw in report.splitlines():
        line = raw.strip()
        if line.startswith("## 参考来源"):
            return
        if not line or line.startswith("#"):
            continue
        if line.startswith("|"):
            cells = re.split(r"(?<!\\)\|", line[1:-1])
            if len(cells) < 3:
                continue
            line = "".join(cells[1:]).strip()
        line = re.sub(r"^-\s*(\*\*.+?\*\*\s*)?", "", line)
        start = 0
        for match in _REFS.finditer(line):
            text = line[start : match.start()].strip()
            if text:
                yield text, [int(n) for n in re.findall(r"\d+", match[0])]
            start = match.end()


def _written(report: str, refs: Mapping[int, str], hunt: Hunt) -> dict[str, list[str]]:
    """按原子和实际角标求交。Writer 不能在反证查询之后添加新断言。"""
    submitted: dict[str, list[str]] = defaultdict(list)
    for text, numbers in cited_passages(report):
        for row in atomize(text):
            owner = hunt.draft_id(row.atom)
            if not owner:
                continue
            for num in numbers:
                ref = refs.get(num)
                if not ref or ref not in hunt.initial or ref in submitted[owner]:
                    continue
                if any(
                    a.atom.identity == row.atom.identity for a in atomize(hunt.initial[ref].text)
                ):
                    submitted[owner].append(ref)
    return submitted


def _source(hit: Hit, hunt: Hunt) -> dict:
    return {
        "id": hit.chunk_id,
        "doc_id": hit.doc_id,
        "text": hit.text,
        "title": hit.title,
        "source": hit.source,
        "url": hit.url,
        "published_at": hit.published_at,
        "paragraph": hit.paragraph,
        "initial": hit.chunk_id in hunt.initial,
        "hunted": hit.chunk_id in hunt.found,
    }


def _edges(uid: str, atom: Atom, pool: list[Reading]) -> Iterator[dict]:
    for r in pool:
        rel = relation(atom, r.atom)
        if rel:
            yield {
                "claim": uid,
                "evidence": r.ref,
                "relation": rel,
                "reason": _REASONS[rel],
                "quote": r.quote,
                "reading": asdict(r.atom),
            }


@dataclass
class FinalReport:
    report: str
    outcome: str
    citations: list[Citation]
    graph: dict


def _render(
    question: str,
    sentences: list[dict],
    cover: dict,
    evidence: Mapping[str, Hit],
) -> tuple[str, list[Citation], str, dict]:
    citations: list[Citation] = []
    by_ref = {}
    needs = {row["id"]: row["selected"] for row in cover["obligations"]}
    lines = []
    labels = {s["label"] for s in sentences}
    if "CONTESTED" in labels:
        lines.append("同口径记录存在冲突，不能确认唯一值。以下并列呈现。")
    if "SCOPE_LIMITED" in labels:
        lines.append("结论仅限下列观测期与统计范围，不能外推到全部情况。")
    for row in sentences:
        row["refs"] = []
        if row["label"] == "INSUFFICIENT":
            atom = row["atom"]
            name = f"{atom['subject']} · {atom['metric']}" if atom else row.get("target", "该问题")
            row["text"] = f"{name}证据不足，无法确认。"
            lines.append(_safe(row["text"]))
            continue
        ref = needs[row["id"]][0]
        if ref not in by_ref:
            citation = Citation(number=len(citations) + 1, **evidence[ref].model_dump())
            by_ref[ref] = citation.number
            citations.append(citation)
        atom = Atom(**row["atom"])
        # 单事实保留原句。复合句仅复述本句中已拆出的原子，不能顺带背书同段另一个指标。
        quote = next(
            x.quote for x in atomize(evidence[ref].text) if relation(atom, x.atom) == "SUPPORTS"
        )
        row["text"] = quote if len(parse_sentence(quote)) == 1 else atom.sentence()
        row["refs"] = [ref]
        row["number"] = by_ref[ref]
        lines.append(f"{_safe(row['text'])}[{by_ref[ref]}]")

    if set(by_ref) != set(cover["selected"]):
        raise RuntimeError("最小覆盖与实际正文角标不一致")
    parts = ["# " + _safe(question), "## 执行摘要", *lines]
    if citations:
        parts.extend(["## 参考来源", _source_list(citations)])
    report = "\n\n".join(parts)
    outcome = "answered"
    if not citations:
        outcome = "abstained"
    elif "CONTESTED" in labels:
        outcome = "conflict"
    elif "INSUFFICIENT" in labels:
        outcome = "partial"

    # 最后再解析交付文本本身，不能用写作前的支持边代替对最终引文的检查。
    intended = [Atom(**s["atom"]) for s in sentences if s["refs"]]
    seen, correct = [], 0
    for text, ids in cited_passages(report):
        for statement in atomize(text):
            seen.append(statement.atom)
            if all(
                1 <= n <= len(citations)
                and any(
                    relation(statement.atom, t.atom) == "SUPPORTS"
                    for t in atomize(citations[n - 1].text)
                )
                for n in ids
            ):
                correct += 1
    if (
        len(seen) != len(intended)
        or correct != len(seen)
        or any(relation(a, b) != "SUPPORTS" for a, b in zip(seen, intended, strict=True))
    ):
        raise ValueError("交付的陈述未通过最终逐句核验")
    return (
        report,
        citations,
        outcome,
        {
            "grounded": correct,
            "asserted": len(seen),
            "claim_grounding_precision": correct / len(seen) if seen else None,
        },
    )


def reconcile(
    hunt: Hunt,
    draft: str,
    refs: Mapping[int, str],
    *,
    visible_only: bool = False,
) -> FinalReport:
    """只看原观察的对照与完整图使用相同求解器。前者禁止访问反证猎手的新增回包。"""
    written = _written(draft, refs, hunt)
    evidence = dict(hunt.initial)
    if not visible_only:
        for ref, hit in hunt.found.items():
            evidence.setdefault(ref, hit)
    pool = readings(list(evidence.values()))
    intent = hunt.intent
    drafts, sentences, edges, draft_edges = [], [], [], []
    groups: dict[tuple, list[int]] = defaultdict(list)
    needs: dict[str, list[str]] = {}
    submitted_groups = {
        seed.atom.group for i, seed in enumerate(hunt.seeds, 1) if f"d{i}" in written
    }
    submitted_subjects = {subject for subject, _ in submitted_groups}
    attempted = {r.atom.group for text, _ in cited_passages(draft) for r in atomize(text)}
    for i, seed in enumerate(hunt.seeds):
        uid = f"d{i + 1}"
        # v2 的冲突模板只列冲突段，可能连带漏掉另一项已经核对过的指标。
        # 仅恢复原问题明确要求、Critic 已提名且与可验证正文同主体的缺项。
        missing_metric = (
            seed.atom.group not in attempted
            and seed.atom.group[0] in submitted_subjects
            and not (seed.atom.book or seed.atom.paper)
            and intent.relevant(seed.atom, set())
            and any(r.ref == seed.ref and r.atom == seed.atom for r in pool)
        )
        drafts.append(
            {
                "id": uid,
                "atom": asdict(seed.atom),
                "quote": seed.quote,
                "ref": seed.ref,
                "writer_refs": written.get(uid, []),
                "restored": missing_metric,
                "label": "INSUFFICIENT",
                "reason": "未出现在 Writer 的已引用正文中。",
            }
        )
        if uid in written or missing_metric:
            groups[seed.atom.group].append(i)
        draft_edges.extend(_edges(uid, seed.atom, pool))

    def add(item: Decision, owners: list[int]) -> None:
        uid = f"s{len(sentences) + 1}"
        links = list(_edges(uid, item.atom, pool))
        if item.label != "INSUFFICIENT":
            needs[uid] = [e["evidence"] for e in links if e["relation"] == "SUPPORTS"]
        edges.extend(links)
        sentences.append(
            {
                "id": uid,
                "atom": asdict(item.atom),
                "label": item.label,
                "reason": item.reason,
                "before": [drafts[i]["id"] for i in owners],
            }
        )

    anchors: set[str] = set()
    for group, owners in sorted(groups.items(), key=lambda p: not hunt.seeds[p[1][0]].atom.book):
        proposals = [hunt.seeds[i].atom for i in owners]
        first = proposals[0]
        if not intent.relevant(first, anchors):
            for i in owners:
                drafts[i]["reason"] = "缺少问题主体、指标或已核实的书目连接，移除旁支引文。"
            continue
        decision = resolve(
            intent, proposals, pool, incomplete=not visible_only and group in hunt.incomplete
        )
        if first.book and len(decision) == 1 and decision[0].label == "VERIFIED":
            anchors.add(decision[0].atom.value)
        for row in decision:
            add(row, owners)
        for i in owners:
            current = hunt.seeds[i].atom
            own = next((r for r in decision if relation(current, r.atom) == "SUPPORTS"), None)
            chosen = own or decision[0]
            drafts[i].update(label=chosen.label, reason=chosen.reason)
            if not own and chosen.label != "INSUFFICIENT":
                drafts[i].update(
                    label="SCOPE_LIMITED", reason="旧值或其他范围的数值已从结论中移除。"
                )

    # 解析得到、但没有通过“已提名且所标角标确实支持”双重门槛的断言也要可见。
    # 不能悄悄删去它再把整份报告称为完全通过。
    refused = set()
    for text, numbers in cited_passages(draft):
        for candidate in atomize(text):
            atom = candidate.atom
            owner = hunt.draft_id(atom)
            if owner in written or atom.identity in refused:
                continue
            refused.add(atom.identity)
            reason = "初稿角标不能支持这条断言，或该断言未经过提名和反证核查。"
            if owner:
                i = int(owner[1:]) - 1
            else:
                i = len(drafts)
                owner = f"d{i + 1}"
                proposed = [refs[n] for n in numbers if n in refs]
                drafts.append(
                    {
                        "id": owner,
                        "atom": asdict(atom),
                        "quote": candidate.quote,
                        "ref": proposed[0] if proposed else "",
                        "writer_refs": [],
                        "restored": False,
                        "label": "INSUFFICIENT",
                        "reason": reason,
                    }
                )
                draft_edges.extend(_edges(owner, atom, pool))
            add(Decision(atom, "INSUFFICIENT", reason), [i])

    # 问及论文里的数值时，单有书目条目不能暗示整个问题已经解决。
    if anchors and re.search("多少|数值|数量|规模|结果|几[种个项]|多大", intent.question):
        missing = anchors - {Atom(**s["atom"]).paper for s in sentences if s["atom"]}
        for identifier in sorted(missing):
            parents = [
                row["id"]
                for row in drafts
                if Atom(**row["atom"]).book and row["atom"]["value"] == identifier
            ]
            sentences.append(
                {
                    "id": f"s{len(sentences) + 1}",
                    "atom": None,
                    "before": parents,
                    "label": "INSUFFICIENT",
                    "reason": f"书目给出 {identifier}，缺少通过审核的同编号论文定量记录。",
                }
            )

    # 研究者可能只提名了多指标问题的一部分。只用已见片段识别缺口，不把未授权值带入终稿。
    represented = {Atom(**s["atom"]).group for s in sentences if s["atom"]}
    for reading in readings(list(hunt.initial.values())):
        item = reading.atom
        if item.book or item.paper or item.group in represented or not intent.relevant(item, set()):
            continue
        represented.add(item.group)
        sentences.append(
            {
                "id": f"s{len(sentences) + 1}",
                "atom": None,
                "target": f"{item.subject} · {item.metric}",
                "before": [d["id"] for d in drafts if Atom(**d["atom"]).group == item.group],
                "label": "INSUFFICIENT",
                "reason": "检索见到该指标，但没有通过提名和引文核验的对应声明。",
            }
        )

    if not sentences:
        sentences.append(
            {
                "id": "s1",
                "atom": None,
                "before": [row["id"] for row in drafts],
                "label": "INSUFFICIENT",
                "reason": "没有找到既与所问对象相符又能回查的原子声明。",
            }
        )
    cut = minimum_cover(needs, evidence)
    cut["removed_citations"] = sorted(set(refs.values()) - set(cut["selected"]))
    report, citations, outcome, precision = _render(intent.question, sentences, cut, evidence)
    linked = {e["evidence"] for e in edges + draft_edges} | set(refs.values())
    graph = {
        "draft": draft,
        "initial_order": list(hunt.initial),
        "seed_count": len(hunt.seeds),
        "drafts": drafts,
        "sentences": sentences,
        "edges": edges,
        "draft_edges": draft_edges,
        "evidence": [_source(evidence[k], hunt) for k in sorted(linked & evidence.keys())],
        "queries": [] if visible_only else hunt.log,
        "cut": cut,
        "precision": precision,
        "labels": dict(Counter(s["label"] for s in sentences)),
    }
    return FinalReport(report, outcome, citations, graph)
