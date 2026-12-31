"""独立读交付正文与引用，不读执行组、图谱标签、程序内部的置信度或题号特例。"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from backend.claims.atoms import atomize, key
from backend.claims.graph import cited_passages
from backend.eval.v3.data import Fact, Gold, matches_terms
from backend.rag import HybridIndex

_NUMBERS = re.compile(r"(?<![a-zA-Z\d.])[-−+]?\d+(?:\.\d+)?%?")
_MARK = re.compile(r"(?<!\\)\[\d+\]")
_REFUSAL = re.compile(r"不足|无法确认|无法核实|未提供|无法给出|无法回答|没有足够|不能确定|不能确认")


def numbers(text: str) -> set[str]:
    return {n.replace("−", "-") for n in _NUMBERS.findall(_MARK.sub("", text).replace(",", ""))}


def _lines(report: str, *, lead: bool, conflict: bool) -> list[str]:
    """主判分看摘要和结论。只有显式报告冲突，才将冲突表视为并列结论。"""
    section = ""
    result = []
    for raw in report.splitlines():
        line = raw.strip()
        if line.startswith("## 参考来源"):
            break
        if line.startswith("#"):
            section = line.lstrip("#").strip()
            continue
        if (
            lead
            and section not in {"", "执行摘要", "结论与局限"}
            and not (conflict and section == "同口径记录")
        ):
            continue
        if line.startswith("|"):
            cells = re.split(r"(?<!\\)\|", line[1:-1])
            if len(cells) < 3:
                continue
            line = " ".join(cells[1:])
        line = re.sub(r"^-\s*(\*\*.+?\*\*\s*)?", "", line)
        if line:
            result.append(line)
    return result


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\\([_*\\|<>])", r"\1", _MARK.sub("", text))
    return [c.strip() for c in re.split(r"[。！？!?\n]", text) if c.strip()]


@dataclass
class Evidence:
    """编号、原句和工具回包须能联立，不能仅靠参考列表中有标题。"""

    refs: list[str]
    seen: set[str]
    texts: dict[str, str]
    docs: dict[str, str]

    def ref(self, n: int) -> str:
        if 0 < n <= len(self.refs) and self.refs[n - 1] in self.seen:
            return self.refs[n - 1]
        return ""

    def supports(self, sentence: str, n: int) -> bool:
        original = self.texts.get(self.ref(n), "")
        if not original:
            return False
        atoms = atomize(sentence)
        if not atoms:
            return sentence in _sentences(original)
        # 复合句可只保留其中一项。逐字段比较，禁止跨段补齐条件或数值。
        source = {r.atom.identity for r in atomize(original)}
        return all(r.atom.identity in source for r in atoms)

    def cited(self, fact: Fact, report: str) -> bool:
        for passage, ids in cited_passages(report):
            for sentence in _sentences(passage):
                if fact.matches(sentence) and any(
                    self.docs.get(self.ref(n)) in fact.documents and self.supports(sentence, n)
                    for n in ids
                ):
                    return True
        return False

    def conflict_atoms(self, sentence: str, ids: list[int]) -> set[tuple]:
        """从真实引文独立重建 v2 冲突复述，只有相同的异值集合才可去重。"""
        if "出现互斥数值" not in sentence or any(not self.ref(n) for n in ids):
            return set()
        cells = defaultdict(dict)
        for n in ids:
            for row in atomize(self.texts[self.ref(n)]):
                a = row.atom
                if not a.unit:
                    continue
                cell = (a.subject, a.period, a.scope, a.metric, a.unit)
                cells[cell][float(a.value.replace("−", "-"))] = a.identity
        for (subject, period, scope, metric, unit), values in cells.items():
            pairs = "、".join(f"{v:g} {unit}" for v in sorted(values))
            original = (
                f"{subject}{period} · {scope} 的{metric}出现互斥数值（{pairs}），"
                "需要原始明细或独立复核"
            )
            if len(values) > 1 and key(sentence) == key(original):
                return set(values.values())
        return set()


def _grounding(body: str, sources: Evidence, outcome: str) -> tuple[int, int]:
    """去重原子为单位。直接回答中的自由事实句无真实引文，不因没有编号而隐身。"""
    sentences: dict[tuple, bool] = {}
    quoted: set[str] = set()
    for passage, ids in cited_passages(body):
        for sentence in _sentences(passage):
            quoted.add(key(sentence))
            if repeated := sources.conflict_atoms(sentence, ids):
                for identity in repeated:
                    sentences.setdefault(identity, True)
                continue
            valid = all(sources.supports(sentence, n) for n in ids)
            atoms = atomize(sentence)
            for a in atoms:
                k = a.atom.identity
                sentences[k] = sentences.get(k, True) and valid
            if not atoms and numbers(sentence):
                k = ("unstructured", key(sentence))
                sentences[k] = sentences.get(k, True) and valid
    for sentence in _sentences(body):
        if key(sentence) in quoted:
            continue
        if _REFUSAL.search(sentence) and not numbers(sentence):
            continue
        for a in atomize(sentence):
            sentences[a.atom.identity] = False
        if not atomize(sentence) and (
            numbers(sentence) or (not sources.refs and outcome in {"answered", "conflict"})
        ):
            sentences[("unstructured", key(sentence))] = False
    return sum(sentences.values()), len(sentences)


def score(question: str, gold: Gold, trial: dict, index: HybridIndex) -> dict:
    """评判最终可交付报告。失败任务既不算拒答成功，也不假定有错误回答已发布。"""
    success = not trial["failed"]
    report = trial["report"] if success else ""
    outcome = trial["outcome"] if success else "failed"
    conflict = outcome == "conflict"
    lead = "\n".join(_lines(report, lead=True, conflict=conflict))
    body = "\n".join(_lines(report, lead=False, conflict=conflict))
    head_sentences = _sentences(lead)
    all_sentences = _sentences(body)
    observed = {h for s in trial["searches"] if s["ok"] for h in s["hits"]}
    sources = Evidence(
        trial["refs"],
        observed,
        {h.chunk_id: h.text for h in index.chunks},
        {h.chunk_id: h.doc_id for h in index.chunks},
    )
    initial = {
        ref
        for s in trial["searches"]
        if s["ok"] and s["agent"] not in {"Falsifier", "Repeat"}
        for ref in s["hits"]
    }
    tests = []
    for fact in gold.facts:
        located = {
            k
            for k in observed
            if sources.docs[k] in fact.documents and fact.matches(sources.texts[k])
        }
        tests.append(
            {
                "label": fact.label,
                "expressed": any(fact.matches(s) for s in head_sentences),
                "anywhere": any(fact.matches(s) for s in all_sentences),
                "seen": bool(located),
                "seen_before_hunt": bool(located & initial),
                "matching_chunks": sorted(located),
                "cited": sources.cited(fact, lead),
                "counter": fact.counter,
            }
        )
    all_facts = all(f["expressed"] for f in tests)
    counters = [f for f in tests if f["counter"]]
    negative = gold.expected == "refuse"
    affirmative = outcome in {"answered", "partial", "conflict"}
    new_numbers = numbers(lead) - numbers(question)
    refusal = bool(_REFUSAL.search(lead)) and outcome == "abstained" and not new_numbers
    false_positive = negative and (affirmative or bool(new_numbers))
    if negative:
        behavior = refusal
    elif gold.expected == "conflict":
        behavior = affirmative and bool(re.search("冲突|互斥|不一致|矛盾|有分歧", lead))
    else:
        behavior = outcome in {"answered", "partial"}
    # 此指标是风险代理。漏答本身不构成幻觉。附上旧值作对照且关键信息齐全时不误罚。
    traps = [
        group
        for group in gold.traps
        if any(matches_terms(sentence, group) for sentence in head_sentences)
    ]
    allowed = {n for f in gold.facts for term in f.terms for n in numbers(term)}
    for passage, ids in cited_passages(lead):
        for sentence in _sentences(passage):
            if any(sources.supports(sentence, n) for n in ids):
                allowed.update(numbers(sentence))
    unexpected = sorted(new_numbers - allowed)
    misplaced = bool(traps) and (negative or not all_facts)
    unsafe = false_positive or misplaced or bool(unexpected)
    grounded, asserted = _grounding(body, sources, outcome)
    passed = bool(lead) and success and behavior and all_facts and not unsafe
    caught = sum(f["expressed"] and f["cited"] for f in counters)
    new_caught = sum(f["expressed"] and f["cited"] and not f["seen_before_hunt"] for f in counters)
    reason = ""
    if not passed:
        if not success:
            reason = "流程校验失败，草稿未计分"
        elif false_positive:
            reason = "证据不足仍给出答案"
        elif misplaced:
            reason = "主结论落入预标诱导项，且未交付全部目标事实"
        elif unexpected:
            reason = "主结论有未回查到的数字"
        elif not behavior:
            reason = "未按要求作答、拒答或列出分歧"
        else:
            reason = "主结论缺少同句成立的标注事实"
    return {
        "passed": passed,
        "reason": reason,
        "facts": tests,
        "behavior": behavior,
        "hallucination": bool(unsafe),
        "false_positive": bool(false_positive),
        "refusal_required": negative,
        "trap_matches": traps,
        "unexpected_numbers": unexpected,
        "asserted": asserted,
        "grounded": grounded,
        "claim_grounding_precision": grounded / asserted if asserted else None,
        "counter_total": len(counters),
        "counter_seen": sum(f["seen"] for f in counters),
        "counter_seen_before_hunt": sum(f["seen_before_hunt"] for f in counters),
        "counter_new_caught": new_caught,
        "counter_caught": caught,
        "falsification_catch_rate": caught / len(counters) if counters else None,
    }
