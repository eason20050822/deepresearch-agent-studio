"""手动材料链路、固定调用对照及真实状态机在测试夹具中的组合测试。"""

import json
from collections import Counter
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.claims.manual import ReviewPacket, audit_packet
from backend.eval.real_protocol import MODEL
from backend.eval.v3.archive import replay_trial
from backend.eval.v3.controls import diagnostic
from backend.eval.v3.data import make_index
from backend.eval.v3.trial import run_trial
from backend.main import create_app
from backend.models import Document
from backend.storage import Repository
from scripts.audit_claims import EXAMPLE


def _packet():
    return json.loads(EXAMPLE.read_bytes())


async def test_manually_submitted_claims_have_exactly_one_falsifier_round(monkeypatch):
    def no_requests(*args, **kwargs):
        pytest.fail("审校入口不应请求网络")

    monkeypatch.setattr(httpx.Client, "send", no_requests)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_requests)
    result = await audit_packet(ReviewPacket.model_validate(_packet()))
    graph = result["graph"]
    assert set(graph["labels"]) == {"INSUFFICIENT", "CONTESTED", "SCOPE_LIMITED", "VERIFIED"}
    assert graph["precision"]["grounded"] == 5
    assert "19小时" not in result["report"] and "19小时" in graph["draft"]
    rejected = next(s for s in graph["sentences"] if s["label"] == "INSUFFICIENT")
    assert not rejected["refs"]
    assert any(
        e["claim"] == rejected["id"] and e["relation"] == "CONTRADICTS" for e in graph["edges"]
    )
    assert all(e["claim"] in {s["id"] for s in graph["sentences"]} for e in graph["edges"])
    for q in graph["queries"]:
        assert all(int(owner[1:]) <= graph["seed_count"] for owner in q["drafts"])


async def test_removing_source_recomputes_cover_and_fragility():
    packet = _packet()
    original = await audit_packet(ReviewPacket.model_validate(packet))
    packet["sources"] = packet["sources"][:-1]
    changed = await audit_packet(ReviewPacket.model_validate(packet))
    before = original["graph"]["cut"]
    after = changed["graph"]["cut"]
    assert before["size"] == after["size"]
    assert len(before["redundant"]) == 1 and after["redundant"] == []
    assert len(before["essential"]) + 1 == len(after["essential"])
    assert len(before["fragile"]) == len(after["fragile"])  # 同一署名的两份副本


def test_audit_api_private_nonpersistent_and_invalid_citations(tmp_path):
    packet = _packet()
    db = tmp_path / "review.db"
    with TestClient(create_app(db)) as client:
        result = client.post("/api/claims/audit", json=packet)
        assert result.status_code == 200 and result.json()["graph"]["labels"]["CONTESTED"] == 2
        broken = packet["draft"].splitlines()[1].replace("[2]", "[99]")
        answer = client.post("/api/claims/audit", json={**packet, "draft": broken}).json()
        assert answer["outcome"] == "abstained" and not answer["refs"]
        assert not answer["graph"]["queries"]
        packet["sources"][0]["url"] = "https://internal.invalid/?token=not-for-display"
        assert "not-for-display" not in client.post("/api/claims/audit", json=packet).text
        malformed = client.post(
            "/api/claims/audit", json={**packet, "draft": "unknown-private-input"}
        )
        assert malformed.status_code == 422 and "private-input" not in malformed.text
    with closing(Repository(db)) as repo:
        assert not repo.unfinished_runs()


@pytest.mark.parametrize(
    "bad",
    [
        "file:///etc/example",
        "javascript:alert(1)",
        "https://name:pw@bad.invalid",
        "https://example.invalid/>foo",
    ],
)
def test_user_source_uris_are_only_links(bad):
    data = _packet()
    data["sources"][0]["url"] = bad
    with pytest.raises(ValidationError):
        ReviewPacket.model_validate(data)


def _exchange():
    count = 0

    async def fake(role, request):
        nonlocal count
        payload = json.loads(request["messages"][1]["content"])
        if role == "Planner":
            body = {"tasks": [{"id": f"q{n}", "question": "查询内部先行印本"} for n in range(1, 4)]}
        elif role == "Researcher":
            if not payload["used"]:
                body = {"action": "hybrid_kb_search", "query": "先行印本"}
            else:
                body = {
                    "action": "finish",
                    "chunk_ids": [row["chunk_id"] for row in payload["observations"][:1]],
                }
        elif role == "Critic":
            body = {"gaps": [], "reject_ids": []}
        else:
            assert role == "Writer"
            body = {"order": [v["id"] for v in payload["evidence"]]}
        count += 1
        return {
            "model": MODEL,
            "id": f"unit-{count}",
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(body, ensure_ascii=False),
                    },
                }
            ],
            "usage": {"prompt_tokens": 24, "completion_tokens": 10, "total_tokens": 34},
        }, 0.001

    return fake


async def test_D_and_C_share_writer_inputs_and_earlier_evidence_but_do_not_copy_results():
    index = make_index(
        [
            Document(
                id=label,
                title=label,
                source="测试",
                url="https://example.invalid",
                topic="transport",
                keywords=["澄湖"],
                published_at="2030-01-01",
                authority=1,
                paragraphs=[sentence],
            )
            for label, sentence in [
                ("先行印本", "澄湖在2021年，按白天口径，客运量为12万人次。"),
                ("后续记录", "澄湖在2022年，按白天口径，客运量为13万人次。"),
            ]
        ]
    )
    question = "澄湖最新的客运量是多少？"
    assert len(index.search("先行印本")) == 1
    a = await run_trial("C", question, index, _exchange())
    b = await run_trial("D", question, index, _exchange())
    assert not a["failed"] and not b["failed"]
    assert a["report"] == b["graph"]["draft"]
    assert "12万人次" in a["report"] and "13万人次" in b["report"] and "12万人次" not in b["report"]

    def requests(t):
        return Counter(json.dumps(c["request"], sort_keys=True) for c in t["calls"])

    assert requests(a) == requests(b)
    assert any(c["new"] for c in b["graph"]["queries"])
    assert "12万人次" in diagnostic(b, question, index, repeat=False)["report"]
    assert "13万人次" in diagnostic(b, question, index, repeat=True)["report"]
    await replay_trial(question, "D", b, index)


@pytest.mark.parametrize("invalid", ["2026-02-29", "2024-13", "2023\n## 假标题"])
def test_publication_date_cannot_inject_report_lines(invalid):
    packet = _packet()
    packet["sources"][0]["published_at"] = invalid
    with pytest.raises(ValidationError):
        ReviewPacket.model_validate(packet)


async def test_equal_quarter_spellings_do_not_break_minimal_cover():
    first = "澄湖在2023年第一季度，按工作日口径，客流量为18万人次。"
    other = first.replace("第一", "第1")
    packet = ReviewPacket.model_validate(
        {
            "question": "澄湖2023年第1季度的客流量是多少？",
            "draft": first + "[2]\n" + other + "[1]",
            "sources": [{"source": "A", "text": other}, {"source": "B", "text": first}],
        }
    )
    result = await audit_packet(packet)
    assert len(result["refs"]) == 1
    assert result["graph"]["labels"] == {"VERIFIED": 1}
    assert result["graph"]["cut"]["fragile"] == []


def test_local_research_api_ignores_external_llm_config_and_rejects_draft(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "real")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://unavailable.invalid")
    packet = _packet()
    with TestClient(create_app(tmp_path / "research.db")) as client:
        assert client.post("/api/claims/research", json=packet).status_code == 422
        packet.pop("draft")
        result = client.post("/api/claims/research", json=packet).json()
        assert result["mode"] == "offline" and result["graph"]["queries"]
        assert result["graph"]["labels"]["CONTESTED"] == 2
        assert "运营时长证据不足" in result["report"] and "19小时" not in result["report"]
        assert client.get("/api/runs").json() == []
