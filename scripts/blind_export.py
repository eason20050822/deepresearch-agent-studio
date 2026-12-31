"""把已经封存的盲测、写作前后证据图和开发练习投影到静态前端，不参与推理或评分。"""

from __future__ import annotations

import json
from collections import Counter

from backend.claims.manual import ReviewPacket, audit_packet
from backend.eval.real_eval import digest
from backend.eval.v3.archive import RESULT, load_case
from backend.eval.v3.data import ARMS, DATA, ROOT
from scripts.audit_claims import EXAMPLE
from scripts.blind_visibility import by_reference, passage_rates
from scripts.freeze_v3 import input_hashes, verify_code


async def tutorial() -> dict:
    """全部变体由实际审校器离线计算。引用只指向前三张卡，删去后续卡不会改变原编号。"""
    packet = json.loads(EXAMPLE.read_bytes())
    alternatives = [
        ("all", "全部资料", set()),
        ("one", "撤掉第二个客流读数", {5}),
        ("historic", "撤掉两条新客流", {4, 5}),
        ("copy", "撤掉重复稿", {7}),
    ]
    scenarios = []
    for key, title, omit in alternatives:
        cards = [c for i, c in enumerate(packet["sources"], 1) if i not in omit]
        material = ReviewPacket.model_validate({**packet, "sources": cards})
        audited = await audit_packet(material)
        scenarios.append({"id": key, "title": title, "omitted": sorted(omit), **audited})
    # 盲测完成后添加的虚构练习，只用于教学，不向任何一次真实推理提供材料。
    exercise = json.loads(EXAMPLE.with_name("cover_exercise.json").read_bytes())
    cover = await audit_packet(ReviewPacket.model_validate(exercise))
    return {
        "packet": packet,
        "scenarios": scenarios,
        "exercise": {"id": "cover", "title": "练习最小覆盖", "packet": exercise, **cover},
    }


async def blind_bundle() -> dict[str, dict]:
    def read(name: str):
        return json.loads((DATA / name).read_bytes())

    result = read(RESULT)
    if (
        result["lineage"]["inputs"] != input_hashes()
        or result["lineage"]["manifest"] != verify_code()
        or result["records_sha256"] != digest(result["cases"])
    ):
        raise ValueError("盲测输入、冻结协议或测量摘要与档案不一致")
    gold = {row["id"]: row for row in read("gold.json")}
    locations = {s["document"]: s for s in read("sources.json")}
    cards = {d["id"]: {**d, "citation": locations[d["id"]]} for d in read("corpus.json")}
    supplement = json.loads((ROOT / "docs/BLIND_V3_SUPPLEMENT.json").read_bytes())
    for uid in supplement["cards"]:
        cards[uid]["supplement"] = supplement
    views = []
    logs = {}
    for row in result["cases"]:
        uid = row["id"]
        record = load_case(DATA, uid)
        if digest(record) != row["raw_sha256"]:
            raise ValueError(f"{uid} 原始记录指纹变更")
        trials = record["arms"]
        logs[uid] = {arm: trials[arm]["calls"] for arm in ARMS}
        arms = {
            arm: {**row["arms"][arm], "report": trial["report"], "reviews": trial["reviews"]}
            for arm, trial in trials.items()
        }
        views.append(
            {
                **row,
                "question": record["question"],
                "completed_at": record["completed_at"],
                "arms": arms,
                "graph": trials["D"]["graph"],
                "visibility": {a: by_reference(t, cards) for a, t in trials.items()},
                "gold": gold[uid],
            }
        )
    counts = Counter(len(calls) for batch in logs.values() for calls in batch.values())
    if (
        0 in counts
        or sum(counts.values()) != result["tasks"]
        or len(views) != 24
        or sum(n * size for n, size in counts.items()) != result["requests"]
    ):
        raise ValueError("盲测的任务数或请求数不完整")
    return {
        "blind": {
            **result,
            "cases": views,
            "cards": cards,
            "visibility_rates": passage_rates(views, {r["id"]: r["visibility"] for r in views}),
        },
        "blind-calls": {"records_sha256": result["records_sha256"], "calls": logs},
        "blind-tutorial": await tutorial(),
    }
