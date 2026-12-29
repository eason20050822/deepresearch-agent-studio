"""真实模型评测的任务执行与只读证据重放。这里不启动模型、不调用外部服务。"""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import fmean

from backend.core.critic import CriticAgent
from backend.core.engine import ResearchEngine
from backend.core.literature import check_paper_chain
from backend.core.researcher import ResearcherAgent
from backend.eval.hop import load_challenge, score_chain, trace_evidence
from backend.eval.metrics import score_case
from backend.eval.real_protocol import (
    DIRECT,
    MODEL,
    SAMPLE,
    WEIGHTS_SHA256,
    AuditedClient,
    Exchange,
)
from backend.eval.run_benchmark import inputs
from backend.llm import LLMError
from backend.models import Run, RunRequest, State
from backend.rag import HybridIndex
from backend.storage import Repository

ARMS = ("direct", "harness")
CONTROL_ARMS = (*ARMS, "pinned")
RESULT = Path("backend/eval/real_llm_results.json")
CONTROL_RESULT = Path("backend/eval/real_refine_control.json")
STRATA = {"M": "多跳对比", "A": "冲突与拒答", "H": "二跳追溯"}


def load_sample() -> tuple[list[tuple[dict, HybridIndex]], dict]:
    original, dataset_sha, corpus_sha = inputs()
    challenge, hop_index, hop_sha = load_challenge()
    by_id = {c["id"]: c for c in original + challenge}
    index = HybridIndex()
    protocol = Path(__file__).with_name("real_protocol.py").read_bytes().replace(b"\r\n", b"\n")
    return [(by_id[k], hop_index if k.startswith("H") else index) for k in SAMPLE], {
        "protocol_sha256": hashlib.sha256(protocol).hexdigest(),
        "dataset_sha256": dataset_sha,
        "corpus_sha256": corpus_sha,
        "hop": hop_sha,
    }


def digest(data: object) -> str:
    raw = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def arm_order(i: int, control: bool = False) -> tuple[str, ...]:
    arms = CONTROL_ARMS if control else ARMS
    # 三组复测在连续六题内覆盖全部排列，避免某一对始终同序。
    if control and i % 6 >= 3:
        arms = arms[::-1]
    offset = i % len(arms)
    return arms[offset:] + arms[:offset]


def usage(calls: list[dict]) -> dict:
    counts = Counter(b["code"] for call in calls for b in call["blocks"])
    repairs = Counter(key for call in calls for key in call["repairs"])
    tokens = [c["response"]["usage"] for c in calls]
    return {
        "prompt_tokens": sum(t["prompt_tokens"] for t in tokens),
        "completion_tokens": sum(t["completion_tokens"] for t in tokens),
        "tokens": sum(t["total_tokens"] for t in tokens),
        "requests": len(calls),
        "blocks": sum(counts.values()),
        "block_types": dict(counts),
        "fences": repairs["unwrap_fence"],
        "retries": repairs["retry"],
        "format_retries": sum(
            "retry" in c["repairs"]
            and any(b["code"] in {"schema", "invalid_json", "truncated"} for b in c["blocks"])
            for c in calls
        ),
    }


async def _direct(question: str, client: AuditedClient) -> Run:
    reply = await client.decide("Direct", {"question": question}, DIRECT)
    return Run(
        mode="real",
        question=question,
        state=State.COMPLETED,
        report=reply.data["answer"],
        outcome=reply.data["outcome"],
    )


async def run_arm(case: dict, index: HybridIndex, arm: str, exchange: Exchange) -> dict:
    if arm not in CONTROL_ARMS:
        raise ValueError(arm)
    client = AuditedClient(exchange)
    question = case["question"]
    events: list[dict] = []
    with closing(Repository(":memory:")) as repo:
        engine = ResearchEngine(repo, index)
        if arm == "pinned":
            engine.researcher = ResearcherAgent(pin_refine=True)
        if case["tier"] == "hop":
            engine.critic = CriticAgent(check_paper_chain)
        start = time.perf_counter_ns()
        try:
            if arm == "direct":
                run = await _direct(question, client)
            else:
                request = RunRequest(question=question, mode="real", web=False, max_reflections=1)
                session = engine.prepare(request, client=client)
                run = await engine.execute(session, raise_errors=True)
        except LLMError as exc:
            run = (
                Run(mode="real", question=question, outcome="failed", state=State.FAILED)
                if arm == "direct"
                else session.run
            )
            run.error = str(exc)
        elapsed = round((time.perf_counter_ns() - start) / 1e6, 3)
        if arm != "direct":
            events = repo.events(run.trace_id)
    if any(c.get("failed") for c in client.calls):
        run.state = State.FAILED
        run.outcome = "failed"
        run.error = run.error or "至少一个分支连续两次未通过校验"
    if run.mode != "real" or not client.calls:
        raise ValueError("缺少真实请求")
    # 同一主判分。直连没有工具机会，引用精度留空。二跳双源支持另列，避免天然惩罚闭卷。
    score = score_case(case, run, events, index)
    chain = None
    if case["tier"] == "hop" and arm != "direct":
        chain = score_chain(case, run, events, index)["passed"]
    host_queries = sorted(e["data"]["query"] for e in events if e["kind"] == "pinned_query")
    return {
        **({"host_queries": host_queries} if arm == "pinned" else {}),
        "score": score,
        "chain_supported": chain,
        "report": run.report,
        "outcome": run.outcome,
        "error": run.error,
        "wall_ms": elapsed,
        **usage(client.calls),
        "citations": [
            {"number": c.number, "chunk_id": c.chunk_id, "text": c.text, "url": c.url}
            for c in run.citations
        ],
        "states": [e["data"]["state"] for e in events if e["kind"] == "state"],
        **trace_evidence(events),
        "calls": client.calls,
    }


def summarize(rows: list[dict], control: bool = False) -> dict:
    groups = {}
    for arm in CONTROL_ARMS if control else ARMS:
        trials = [r[arm] for r in rows]
        groups[arm] = {
            **usage([call for t in trials for call in t["calls"]]),
            "passed": sum(t["score"]["passed"] for t in trials),
            "total": len(trials),
            "strata": {
                label: sum(r[arm]["score"]["passed"] for r in rows if r["id"].startswith(prefix))
                for prefix, label in STRATA.items()
            },
            "wall_ms": round(sum(t["wall_ms"] for t in trials), 3),
            "mean_ms": round(fmean(t["wall_ms"] for t in trials), 3),
            "mean_tokens": round(fmean(t["tokens"] for t in trials), 2),
            "refinements": sum(len(t["refinements"]) for t in trials),
            "chain_supported": sum(t["chain_supported"] is True for t in trials)
            if arm != "direct"
            else None,
        }
    left, right = ("harness", "pinned") if control else ARMS
    wins = sum(r[right]["score"]["passed"] and not r[left]["score"]["passed"] for r in rows)
    losses = sum(r[left]["score"]["passed"] and not r[right]["score"]["passed"] for r in rows)
    return {
        **groups,
        "wins": wins,
        "losses": losses,
        "ties": len(rows) - wins - losses,
        "percentage_points": round((wins - losses) * 100 / len(rows), 2),
    }


async def replay_arm(case: dict, index: HybridIndex, arm: str, before: dict) -> None:
    """按实际请求匹配原始回包。并行分支可重排，不能少调用、复用回包或静默联网。"""
    unused = list(before["calls"])

    async def recorded(role: str, request: dict) -> tuple[dict, float]:
        for i, c in enumerate(unused):
            if c["role"] == role and c["request"] == request:
                unused.pop(i)
                return c["response"], c["wall_ms"]
        raise ValueError(f"{case['id']} / {arm} / {role} 找不到完全相同的请求")

    after = await run_arm(case, index, arm, recorded)
    if unused or Counter(map(digest, before["calls"])) != Counter(map(digest, after["calls"])):
        raise ValueError(f"{case['id']} / {arm} 调用、修复或拦截事件不一致")
    ms = before["wall_ms"]
    if not math.isfinite(ms) or ms < max(c["wall_ms"] for c in before["calls"]):
        raise ValueError("任务墙钟必须覆盖任意单次请求")
    if {**after, "wall_ms": ms, "calls": before["calls"]} != before:
        raise ValueError(f"{case['id']} / {arm} 判分、证据链或用量与原始记录不符")


async def verify_archive(data: dict) -> None:
    sample, hashes = load_sample()
    control = data["schema_version"] == 2
    if data["schema_version"] not in (1, 2) or data["inputs"] != hashes:
        raise ValueError("评测协议、数据集或语料已变化")
    if data["model"]["alias"] != MODEL or data["model"]["sha256"] != WEIGHTS_SHA256:
        raise ValueError("模型或权重指纹不符")
    rows = data["cases"]
    if not data["server"]["stopped"] or digest(rows) != data["records_sha256"]:
        raise ValueError("服务清理状态或原始记录指纹不符")
    ids = set()
    for i, ((case, index), row) in enumerate(zip(sample, rows, strict=True)):
        if (
            row["id"] != case["id"]
            or row["question"] != case["question"]
            or row["order"] != list(arm_order(i, control))
        ):
            raise ValueError("配对样本、题面或顺序不符")
        if control:
            pinned = row["pinned"]
            executed = sorted(s["query"] for s in pinned["searches"] if s["round"])
            if executed != pinned["host_queries"]:
                raise ValueError("宿主补查记录与实际工具请求不符")
        for arm in row["order"]:
            for call in row[arm]["calls"]:
                response_id = call["response"]["id"]
                if not response_id or response_id in ids:
                    raise ValueError("响应 ID 缺失或被重复使用")
                ids.add(response_id)
            await replay_arm(case, index, arm, row[arm])
    if summarize(rows, control) != data["summary"]:
        raise ValueError("逐题计量和汇总不符")
