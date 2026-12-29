"""用同一状态机对 12 道书目追溯题做配对消融，另设等检索次数的原题重试对照。"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean, median

from backend.core.critic import CriticAgent
from backend.core.engine import ResearchEngine
from backend.core.literature import check_paper_chain
from backend.core.session import Session
from backend.eval.hop import (
    HERE,
    MODES,
    audit_question,
    load_challenge,
    score_chain,
    trace_evidence,
)
from backend.eval.strategies import execute_strategy
from backend.models import Review
from backend.rag import HybridIndex
from backend.storage import Repository

ROOT = HERE.parents[1]
OUTPUT = Path("backend/eval/hop_results.json")
ARMS = {
    "react": "Single-ReAct",
    "no_refine": "Multi-Agent (No-Refine)",
    "full": "Multi-Agent (Full)",
    "repeat": "Multi-Agent (Repeat query)",
}


def _repeat_original(session: Session) -> Review:
    review = check_paper_chain(session)
    for issue in review.feedback:
        if issue.query:
            issue.query = session.run.question
    return review


async def evaluate(case: dict, index: HybridIndex, arm: str) -> tuple[dict, float]:
    if arm not in ARMS:
        raise ValueError(arm)
    repo = Repository(":memory:")
    try:
        engine = ResearchEngine(repo, index)
        engine.critic = CriticAgent(_repeat_original if arm == "repeat" else check_paper_chain)
        start = time.perf_counter_ns()
        run = await execute_strategy(
            engine,
            "react" if arm == "react" else "multi",
            case["question"],
            0,
            max_reflections=0 if arm == "no_refine" else 1,
        )
        elapsed = round((time.perf_counter_ns() - start) / 1e6, 3)
        events = repo.events(run.trace_id)
        score = score_chain(case, run, events, index)
        return {
            "passed": score["passed"],
            "reason": score["reason"],
            "fact_hits": score["fact_hits"],
            "outcome": run.outcome,
            "report": run.report,
            "citations": [c.chunk_id for c in run.citations],
            "prompt_tokens": run.usage.prompt_tokens,
            "completion_tokens": run.usage.completion_tokens,
            "tokens": run.usage.prompt_tokens + run.usage.completion_tokens,
            **trace_evidence(events),
        }, elapsed
    finally:
        repo.close()


def audit_pair(case: dict, audit: dict, arms: dict, index: HybridIndex) -> None:
    """独立验证检索轨迹。首轮审计覆盖 Planner 的拆题与 ReAct 的改写。"""
    anchor = audit["anchor"]
    source, target = (s["doc_id"] for s in audit["sources"])
    initial = arms["no_refine"]["searches"]
    inspected = set()
    for arm, row in arms.items():
        before = [s for s in row["searches"] if not s["round"]]
        if arm != "react" and initial != before:
            raise ValueError(f"{case['id']} 多角色首轮工具证据不一致")
        for search in before:
            query = search["query"]
            if query in inspected:
                continue
            inspected.add(query)
            if anchor in query or any(
                h.doc_id == target
                for mode in MODES
                for h in index.search(query, len(index.chunks), mode)
            ):
                raise ValueError(f"{case['id']} 首轮子查询泄漏结果 {query}")
    full, repeat = arms["full"], arms["repeat"]
    if arms["no_refine"]["reviews"] != full["reviews"][:1]:
        raise ValueError("首轮 Critic 评审不一致")
    if not any(hit.startswith(source + ":") for s in initial for hit in s["hits"]):
        raise ValueError("首轮未取得书目")
    if full["refinements"] != [[anchor]] or repeat["refinements"] != [[case["question"]]]:
        raise ValueError("未按预定干预执行")
    if [s["mode"] for s in full["searches"]] != [s["mode"] for s in repeat["searches"]]:
        raise ValueError("原题重试未配平检索次数与模式")
    if not any(
        s["round"] == 1
        and s["query"] == anchor
        and any(key.startswith(target + ":") for key in s["hits"])
        for s in full["searches"]
    ):
        raise ValueError("未在补查工具回包中找到目标证据")


def summarize(rows: list[dict]) -> dict:
    groups = {}
    for arm, name in ARMS.items():
        trials = [r["arms"][arm] for r in rows]
        groups[arm] = {
            "name": name,
            "passed": sum(t["passed"] for t in trials),
            "total": len(rows),
            "tokens": round(fmean(t["tokens"] for t in trials), 2),
            "latency_ms": round(fmean(median(t["timings_ms"]) for t in trials), 3),
            "searches": sum(len(t["searches"]) for t in trials),
        }
    pairs = [(r["arms"]["full"], r["arms"]["no_refine"]) for r in rows]
    wins = sum(a["passed"] and not b["passed"] for a, b in pairs)
    losses = sum(b["passed"] and not a["passed"] for a, b in pairs)
    extra = sum(a["tokens"] - b["tokens"] for a, b in pairs)
    return {
        "groups": groups,
        "delta": {
            "wins": wins,
            "losses": losses,
            "ties": len(rows) - wins - losses,
            "percentage_points": round(100 * (wins - losses) / len(rows), 2),
            "tokens": round(extra / len(rows), 2),
            "total_tokens": extra,
            "latency_ms": round(
                fmean(median(a["timings_ms"]) - median(b["timings_ms"]) for a, b in pairs), 3
            ),
        },
    }


async def run_ablation(reference: dict | None = None) -> dict:
    cases, index, hashes = load_challenge()
    names = list(ARMS)
    rows = []
    for number, case in enumerate(cases):
        audit = audit_question(case, index)
        arms: dict[str, dict] = {}
        times: dict[str, list[float]] = {name: [] for name in names}
        # 每题轮换四次，各臂分别排在第 1、2、3、4 位。只读复测每臂执行一次。
        for trial in range(1 if reference else len(names)):
            offset = (number + trial) % len(names)
            for name in names[offset:] + names[:offset]:
                row, elapsed = await evaluate(case, index, name)
                if arms.setdefault(name, row) != row:
                    raise ValueError(f"{case['id']} / {name} 多次运行的非计时字段不一致")
                times[name].append(elapsed)
        audit_pair(case, audit, arms, index)
        for name, row in arms.items():
            if reference:
                times[name] = reference["cases"][number]["arms"][name]["timings_ms"]
            if len(times[name]) != len(names) or not all(
                type(t) in (int, float) and math.isfinite(t) and t > 0 for t in times[name]
            ):
                raise ValueError(f"{case['id']} / {name} 原始计时不完整")
            row["timings_ms"] = times[name]
        entry = {
            "id": case["id"],
            "question": case["question"],
            **audit,
            "arms": {k: arms[k] for k in names},
        }
        if reference and entry != reference["cases"][number]:
            raise ValueError(f"{case['id']} 原始证据、判分或用量与归档不符")
        rows.append(entry)
    result = {
        "schema_version": 1,
        **hashes,
        "corpus_size": len(index.chunks),
        "recorded_at": reference["recorded_at"]
        if reference
        else datetime.now(timezone.utc).isoformat(),
        "runtime": reference["runtime"]
        if reference
        else f"{platform.system()} · Python {platform.python_version()}",
        "timing_repeats": len(names),
        "token_unit": "estimated",
        "summary": summarize(rows),
        "cases": rows,
    }
    if reference is not None and result != reference:
        raise ValueError("二跳消融输入、逐题结果或配对汇总发生变化")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只读复跑与校验归档，保留原始墙钟样本")
    parser.add_argument("--output-root", type=Path, default=ROOT)
    args = parser.parse_args()
    path = args.output_root / OUTPUT
    reference = json.loads(path.read_bytes()) if args.check else None
    result = asyncio.run(run_ablation(reference))
    if not args.check:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n"
        )
        temp.replace(path)
    for group in result["summary"]["groups"].values():
        print(
            f"{group['name']:<28} {group['passed']:>2}/{group['total']} | "
            f"{group['tokens']:.2f} est. tokens | {group['latency_ms']:.3f} ms"
        )
    print("Full - No-Refine", result["summary"]["delta"])


if __name__ == "__main__":
    main()
