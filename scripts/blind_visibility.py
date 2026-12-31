"""只读索引。把实测回包中的片段映射到模型请求编号，不执行工具或重新判分。"""

from __future__ import annotations

import json
from collections import defaultdict

from backend.eval.v3.stats import draws_for, percentile

# 只认模型请求结构化字段中的 (片段 ID, 完整原句)。不在提示词里做子串搜索。
_FIELDS = {
    "Direct": (),
    "Planner": (),
    "Researcher": ("observations",),
    "Critic": ("history", "claims"),
    "Writer": ("evidence",),
}


def by_reference(trial: dict, cards: dict) -> dict:
    """编号是原始 calls 数组的 1 起位置，重试也保留。空白表示没有对应记录。"""
    found = {ref for search in trial["searches"] if search["ok"] for ref in search["hits"]}
    refs = defaultdict(lambda: defaultdict(list))
    roles = defaultdict(list)
    for number, call in enumerate(trial["calls"], 1):
        role = call["role"]
        roles[role].append(number)
        message = next(msg for msg in call["request"]["messages"] if msg["role"] == "user")
        body = json.loads(message["content"])
        accepted = call.get("accepted") or {}
        seen = set()
        for field in _FIELDS[role]:
            for item in body[field]:
                ref = item["id" if field == "evidence" else "chunk_id"]
                doc = ref.split(":")[0]
                if ref not in found or item["text"] not in cards[doc]["paragraphs"]:
                    raise ValueError(f"{role} 第 {number} 次请求的 {ref} 与工具原句不一致")
                seen.add(ref)
                if number not in refs[ref][field]:
                    refs[ref][field].append(number)
        selections = {}
        if role == "Researcher" and accepted.get("action") == "finish":
            selections["chosen"] = accepted["chunk_ids"]
        elif role == "Writer" and accepted:
            selections["order"] = accepted["order"]
            for key in ("summary", "conclusion"):
                if accepted[key]:
                    selections[key] = accepted[key]["refs"]
        for key, choices in selections.items():
            for ref in dict.fromkeys(choices):
                if ref not in seen:
                    raise ValueError(f"{role} 第 {number} 次请求选择了本次未收到的 {ref}")
                refs[ref][key].append(number)
    return {"roles": dict(roles), "refs": {k: dict(v) for k, v in refs.items()}}


def passage_rates(rows: list[dict], indices: dict) -> dict:
    """事后可见性描述。按原题、原分层同步抽样，不将同一题内的多项事实当成独立样本。"""
    draws = draws_for(rows)
    stages = ("observations", "chosen", "history", "claims", "evidence", "order", "prose", "cited")
    result = {}
    for arm in "ABCD":
        counts = {key: [] for key in stages}
        denominators = []
        for row in rows:
            refs = indices[row["id"]][arm]["refs"]
            trial = row["arms"][arm]
            facts = [f for f in trial["score"]["facts"] if f["counter"]]
            denominators.append(len(facts))
            for key in stages:
                if key == "cited":
                    count = trial["score"]["counter_caught"]
                else:
                    fields = ("summary", "conclusion") if key == "prose" else (key,)
                    count = sum(
                        any(
                            refs.get(ref, {}).get(field)
                            for ref in fact["matching_chunks"]
                            for field in fields
                        )
                        for fact in facts
                    )
                counts[key].append(count)
        total = sum(denominators)
        sampled = [(seq, sum(denominators[i] for i in seq)) for seq in draws]
        results = {}
        for key, values in counts.items():
            samples = sorted(sum(values[i] for i in seq) / n for seq, n in sampled if n)
            results[key] = {
                "count": total,
                "total": sum(values),
                "estimate": round(sum(values) / total, 8),
                "low": round(percentile(samples, 0.025), 8),
                "high": round(percentile(samples, 0.975), 8),
                "valid_draws": len(samples),
            }
        result[arm] = results
    return result
