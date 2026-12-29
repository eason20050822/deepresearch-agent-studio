"""仅测试协议边界与档案重放，不把测试回包写进任何实测产物。"""

import json
from copy import deepcopy

import httpx
import pytest

from backend.eval.real_eval import arm_order, load_sample, replay_arm, run_arm
from backend.eval.real_protocol import (
    MODEL,
    SAMPLE,
    AuditedClient,
    Rejected,
    read_response,
    validate_decision,
)
from backend.llm import LLMError
from scripts.local_llama import server


def response(content: str) -> dict:
    return {
        "model": MODEL,
        "choices": [
            {"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def test_sample_pairing_is_balanced_and_order_alternates():
    sample, _ = load_sample()
    assert tuple(c["id"] for c, _ in sample) == SAMPLE
    assert len(set(SAMPLE)) == 12
    assert [sum(k.startswith(prefix) for k in SAMPLE) for prefix in "MAH"] == [4, 4, 4]
    assert [c["expected"] for c, _ in sample[4:8]] == ["conflict", "conflict", "abstain", "abstain"]
    assert arm_order(0) == arm_order(1)[::-1]


def test_no_usage_estimate_or_alias_substitution():
    raw = response("{}")
    with pytest.raises(ValueError):
        read_response({**raw, "model": "other"}, 1.0)
    with pytest.raises(ValueError):
        read_response(raw, -1)
    raw["usage"]["prompt_tokens"] = 2
    with pytest.raises(ValueError):
        read_response(raw, 10)
    raw.pop("usage")
    with pytest.raises(KeyError):
        read_response(raw, 10)


def test_untrusted_output_cannot_create_references_or_quotes():
    audit = {"blocks": [], "repairs": []}
    selected = validate_decision(
        "Researcher",
        {"used": ["hybrid_kb_search"], "observations": [{"chunk_id": "seen"}]},
        '{"action":"finish","chunk_ids":["seen","ghost"]}',
        audit,
    )
    assert selected["chunk_ids"] == ["seen"]
    outline = validate_decision(
        "Writer",
        {"evidence": [{"id": "seen", "text": "本轮结果为三次。"}]},
        json.dumps(
            {
                "order": ["ghost", "seen"],
                "summary": {"text": "本轮结果为十次。", "refs": ["seen"]},
                "conclusion": {"text": "本轮结果为三次。", "refs": ["seen"]},
            }
        ),
        audit,
    )
    assert outline["order"] == ["seen"] and not outline["summary"] and outline["conclusion"]
    assert [v["code"] for v in audit["blocks"]] == [
        "unknown_reference",
        "unknown_reference",
        "unsupported_quote",
    ]
    with pytest.raises(Rejected, match="补查"):
        validate_decision(
            "Researcher",
            {"used": [], "correction": "original"},
            '{"action":"hybrid_kb_search","query":"modified"}',
            audit,
        )


async def test_no_offline_fallback_when_decisions_repeatedly_fail():
    async def invalid(role, request):
        return response("invalid"), 10

    client = AuditedClient(invalid)
    with pytest.raises(LLMError):
        await client.complete("Planner", {"question": "测试"}, lambda: pytest.fail("离线回调"))
    assert len(client.calls) == 2
    assert client.calls[-1]["failed"]


async def test_failed_attempts_metered_and_replay_rejects_edits(monkeypatch):
    def network_forbidden(*args, **kwargs):
        pytest.fail("只读复核不能调用网络")

    monkeypatch.setattr(httpx.AsyncClient, "send", network_forbidden)
    sample, _ = load_sample()
    case, index = sample[6]
    outputs = iter(["{}", '```json\n{"answer":"证据不足，无法确认","outcome":"abstained"}\n```'])

    async def exchange(role, request):
        assert role == "Direct"
        assert json.loads(request["messages"][1]["content"]) == {"question": case["question"]}
        return response(next(outputs)), 0.001

    row = await run_arm(case, index, "direct", exchange)
    assert row["tokens"] == 30 and row["format_retries"] == 1
    assert row["fences"] == 1 and row["score"]["passed"]
    await replay_arm(case, index, "direct", row)
    tampered = deepcopy(row)
    tampered["calls"][0]["request"]["messages"][0]["content"] = "篡改"
    with pytest.raises(ValueError, match="请求"):
        await replay_arm(case, index, "direct", tampered)
    tampered = deepcopy(row)
    tampered["score"]["passed"] = False
    with pytest.raises(ValueError, match="判分"):
        await replay_arm(case, index, "direct", tampered)


def test_mismatched_weights_fail_before_any_process_starts(tmp_path):
    model = tmp_path / "wrong.gguf"
    model.write_bytes(b"test fixture")
    with pytest.raises(ValueError, match="SHA-256"):
        with server(model, model, "none", {}):
            pytest.fail("不应启动服务")
