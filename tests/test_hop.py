"""反例优先。改动书目、证据、标签或首轮查询，不允许靠预先填好的 ID 过关。"""

from copy import deepcopy

import pytest

from backend.core.critic import CriticAgent
from backend.core.engine import ResearchEngine
from backend.core.literature import check_paper_chain
from backend.eval.hop import MODES, audit_question, load_challenge, score_chain
from backend.eval.run_hop_ablation import ARMS, audit_pair, evaluate
from backend.eval.strategies import execute_strategy
from backend.models import Claim, RunRequest
from backend.rag import HybridIndex
from backend.storage import Repository


def test_all_routes_exclude_result_even_without_top_k_cutoff():
    cases, index, _ = load_challenge()
    assert len({f["doc_id"] for c in cases for f in c["facts"]}) == 24
    assert {d.id for d in index.documents}.isdisjoint(d.id for d in HybridIndex().documents)
    for case in cases:
        audit = audit_question(case, index)
        assert set(audit["routes"]) == set(MODES)
        for route in audit["routes"].values():
            assert route["source_rank"] <= 5 and route["target_rank"] is None
            assert route["followup_rank"] <= 5
        assert "github.com" in audit["sources"][0]["url"]
        assert "arxiv.org/abs/" in audit["sources"][1]["url"]


def test_leakage_even_via_an_extra_keyword_fails_the_audit():
    cases, index, _ = load_challenge()
    case = cases[0]
    target = next(d for d in index.documents if d.id == case["facts"][1]["doc_id"])
    target.keywords.append("Whisper")
    with pytest.raises(ValueError, match="泄漏"):
        audit_question(case, HybridIndex(index.documents))


async def test_bridge_drives_the_query_not_the_answer_key():
    cases, index, _ = load_challenge()
    case = cases[0]
    link, result = case["facts"]
    anchor = link["terms"][0]
    revised = "2001.77777"
    for doc in index.documents:
        if doc.id in (link["doc_id"], result["doc_id"]):
            doc.paragraphs[0] = doc.paragraphs[0].replace(anchor, revised)
    row, _ = await evaluate(case, HybridIndex(index.documents), "full")
    assert row["refinements"] == [[revised]]
    assert len(row["citations"]) == 2 and not row["passed"]


async def test_paired_control_and_audit_of_rewritten_queries():
    cases, index, _ = load_challenge()
    case = cases[2]
    arms = {arm: (await evaluate(case, index, arm))[0] for arm in ARMS}
    audit = audit_question(case, index)
    audit_pair(case, audit, arms, index)
    assert arms["no_refine"]["fact_hits"] == 1
    assert arms["repeat"]["fact_hits"] == 1
    assert arms["full"]["fact_hits"] == 2
    assert len(arms["repeat"]["searches"]) == len(arms["full"]["searches"])
    arms["react"]["searches"][0]["query"] = audit["anchor"]
    with pytest.raises(ValueError, match="子查询泄漏"):
        audit_pair(case, audit, arms, index)


async def test_removing_the_paper_cannot_be_rescued_by_a_decoy():
    cases, index, _ = load_challenge()
    case = cases[3]
    docs = [d for d in index.documents if d.id != case["facts"][1]["doc_id"]]
    row, _ = await evaluate(case, HybridIndex(docs), "full")
    assert row["outcome"] == "partial" and not row["passed"]
    assert len(row["citations"]) == 1
    assert not row["reviews"][-1]["passed"]


def test_wrong_paper_and_unobserved_quote_cannot_close_the_gap():
    cases, index, _ = load_challenge()
    repo = Repository(":memory:")
    try:
        session = ResearchEngine(repo, index).prepare(RunRequest(question=cases[0]["question"]))
        for fact in (cases[0]["facts"][0], cases[1]["facts"][1], cases[0]["facts"][1]):
            hit = next(h for h in index.chunks if h.doc_id == fact["doc_id"])
            session.claims.append(Claim(task_id="t", text=hit.text, chunk_id=hit.chunk_id))
            if fact != cases[0]["facts"][1]:
                session.observe([hit], task_id="t")
        review = check_paper_chain(session)
        assert {f.issue for f in review.feedback} == {"gap", "unsupported"}
        assert review.accepted == session.claims[:1]
    finally:
        repo.close()


async def test_scoring_checks_tool_provenance_and_not_architecture():
    cases, index, _ = load_challenge()
    repo = Repository(":memory:")
    try:
        case = cases[0]
        engine = ResearchEngine(repo, index)
        engine.critic = CriticAgent(check_paper_chain)
        run = await execute_strategy(engine, "multi", case["question"], 0, max_reflections=1)
        events = repo.events(run.trace_id)
        run.reflections = 0
        assert score_chain(case, run, events, index)["passed"]
        assert not score_chain(case, run, [], index)["passed"]
        tampered = deepcopy(run)
        tampered.citations[-1].text += "编造。"
        assert not score_chain(case, tampered, events, index)["passed"]
    finally:
        repo.close()
