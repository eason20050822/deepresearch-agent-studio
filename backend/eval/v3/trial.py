"""实际执行和档案重放共用的唯一路径。函数不接收题号、类别、金标或检索期望。"""

from __future__ import annotations

import time
from contextlib import closing

from backend.claims.engine import GraphResearchEngine, is_bibliographic
from backend.core.critic import CriticAgent
from backend.core.engine import ResearchEngine
from backend.core.literature import check_paper_chain
from backend.core.researcher import ResearcherAgent
from backend.eval.hop import trace_evidence
from backend.eval.real_eval import usage
from backend.eval.real_protocol import (
    DIRECT,
    AuditedClient,
    Exchange,
    Rejected,
    read_response,
    request_for,
    validate_decision,
)
from backend.eval.v3.data import ARMS
from backend.llm import LLMError
from backend.models import Run, RunRequest, State
from backend.rag import HybridIndex
from backend.storage import Repository


async def _single(question: str, client: AuditedClient) -> Run:
    """A 严格一次生成。允许去代码围栏，格式失败也不能多发第二次。"""
    payload = {"question": question}
    request = request_for("Direct", DIRECT, payload)
    response, wall = await client.exchange("Direct", request)
    text, _, _ = read_response(response, wall)
    call = {
        "role": "Direct",
        "attempt": 1,
        "request": request,
        "response": response,
        "wall_ms": wall,
        "repairs": [],
        "blocks": [],
    }
    client.calls.append(call)
    try:
        if response["choices"][0]["finish_reason"] != "stop":
            raise Rejected("truncated", "单次回答被截断。")
        answer = validate_decision("Direct", payload, text, call)
    except Rejected as exc:
        call["blocks"].append({"code": exc.code, "detail": str(exc)})
        call["failed"] = True
        raise LLMError("直连唯一一次输出未通过格式校验") from None
    call["accepted"] = answer
    return Run(
        question=question,
        mode="real",
        state=State.COMPLETED,
        report=answer["answer"],
        outcome=answer["outcome"],
    )


def _searches(events: list[dict]) -> list[dict]:
    searches = []
    step = 0
    for event in events:
        entry = event["data"]
        if event["kind"] == "refine":
            step += 1
        if (
            event["kind"] != "span_end"
            or entry["kind"] != "tool"
            or entry["name"] != "hybrid_kb_search"
        ):
            continue
        searches.append(
            {
                "agent": entry["agent"],
                "round": step,
                **entry["inputs"],
                "hits": [h["chunk_id"] for h in (entry["output"] or {}).get("hits", [])],
                "ok": entry["status"] in {"ok", "degraded"},
                "status": entry["status"],
            }
        )
    return sorted(
        searches, key=lambda s: (s["agent"] == "Falsifier", s["round"], s["query"], s["mode"])
    )


async def run_trial(arm: str, question: str, index: HybridIndex, exchange: Exchange) -> dict:
    if arm not in ARMS:
        raise ValueError("未知实验组")
    client = AuditedClient(exchange)
    events = []
    session = None
    with closing(Repository(":memory:")) as repo:
        engine = GraphResearchEngine(repo, index) if arm == "D" else ResearchEngine(repo, index)
        if arm == "C":
            engine.researcher = ResearcherAgent(pin_refine=True)
        if arm != "D" and is_bibliographic(question):
            engine.critic = CriticAgent(check_paper_chain)
        start = time.perf_counter_ns()
        try:
            if arm == "A":
                run = await _single(question, client)
            else:
                session = engine.prepare(
                    RunRequest(question=question, mode="real", web=False, max_reflections=1),
                    client=client,
                )
                run = await engine.execute(session, raise_errors=True)
        except LLMError as exc:
            run = (
                session.run if session else Run(question=question, mode="real", state=State.FAILED)
            )
            run.error = str(exc)
        elapsed = round((time.perf_counter_ns() - start) / 1e6, 3)
        if session:
            events = repo.events(run.trace_id)

    if not client.calls or run.mode != "real":
        raise ValueError("真实模型请求缺失")
    failed = run.state != State.COMPLETED or any(call.get("failed") for call in client.calls)
    trace = trace_evidence(events)
    trial = {
        "failed": failed,
        "error": run.error or ("至少一个分支连续两次校验失败" if failed else ""),
        "outcome": run.outcome or "failed",
        "report": run.report,
        "refs": [c.chunk_id for c in run.citations],
        "wall_ms": elapsed,
        **usage(client.calls),
        "states": [e["data"]["state"] for e in events if e["kind"] == "state"],
        "searches": _searches(events),
        "reviews": trace["reviews"],
        "refinements": trace["refinements"],
        "host_queries": sorted(e["data"]["query"] for e in events if e["kind"] == "pinned_query"),
        "calls": client.calls,
    }
    if arm == "D":
        assert session is not None
        trial["graph"] = session.claim_graph
    return trial
