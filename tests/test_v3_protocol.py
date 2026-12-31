"""固定协议边界。所有合成服务响应只存在于单元测试，不发布到实验档案。"""

import inspect
import json
import os
from collections import Counter
from copy import deepcopy
from itertools import permutations

import pytest

from backend.eval.real_protocol import MODEL
from backend.eval.v3.archive import replay_trial
from backend.eval.v3.data import ARMS, order_for
from backend.eval.v3.trial import run_trial
from backend.rag import HybridIndex
from scripts import gpu_lock


def test_gpu_lock_polls_without_touching_other_holders_then_releases_on_error(
    monkeypatch, tmp_path
):
    slot = tmp_path / "gpu.lock"
    slot.write_text("someone-else", encoding="ascii")
    waited = []

    def step(seconds):
        assert slot.read_text(encoding="ascii") == "someone-else"
        waited.append(seconds)
        if len(waited) == 2:
            slot.unlink()

    monkeypatch.setattr(gpu_lock.time, "sleep", step)
    with pytest.raises(ArithmeticError), gpu_lock.gpu_lease(slot) as record:
        assert waited == [15, 15] and slot.exists()
        assert record["poll_seconds"] == 15
        raise ArithmeticError
    assert not slot.exists()
    with gpu_lock.gpu_lease(slot) as second:
        assert slot.is_file()
    assert not slot.exists() and second["released"] >= second["acquired"]


def test_interrupted_wait_preserves_existing_owner(monkeypatch, tmp_path):
    slot = tmp_path / "lock"
    slot.write_bytes(b"busy")

    def stop(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(gpu_lock.time, "sleep", stop)
    with pytest.raises(KeyboardInterrupt), gpu_lock.gpu_lease(slot):
        pytest.fail("occupied GPU")
    assert slot.read_bytes() == b"busy"


def test_replaced_lease_is_not_removed(tmp_path):
    slot = tmp_path / "lease"
    if os.name == "nt":
        with gpu_lock.gpu_lease(slot), pytest.raises(PermissionError):
            slot.unlink()
        assert not slot.exists()
        return
    with pytest.raises(RuntimeError, match="归属"), gpu_lock.gpu_lease(slot):
        slot.unlink()
        slot.write_bytes(b"new owner")
    assert slot.read_bytes() == b"new owner"


def test_all_twenty_four_permutations_and_input_partition():
    orders = [order_for(i) for i in range(24)]
    assert set(orders) == set(permutations(ARMS))
    for pos in range(4):
        assert Counter(order[pos] for order in orders) == dict.fromkeys(ARMS, 6)
    assert list(inspect.signature(run_trial).parameters) == ["arm", "question", "index", "exchange"]


def reply(text):
    return {
        "model": MODEL,
        "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 36, "completion_tokens": 12, "total_tokens": 48},
    }


async def test_single_turn_answer_cannot_get_a_free_retry():
    question = "小站今日有客流记录吗？"
    attempted = []

    async def malformed(role, req):
        assert role == "Direct" and json.loads(req["messages"][1]["content"]) == {
            "question": question
        }
        attempted.append(role)
        return reply("{bad"), 0.001

    row = await run_trial("A", question, HybridIndex([]), malformed)
    assert attempted == ["Direct"] and row["failed"] and not row["report"]
    assert (row["requests"], row["tokens"], row["retries"], row["blocks"]) == (1, 48, 0, 1)
    await replay_trial(question, "A", row, HybridIndex([]))


async def test_four_real_paths_never_fall_back_to_simulation():
    async def rejected(role, req):
        return reply('{"invented":false}'), 0.001

    for arm in ARMS:
        row = await run_trial(arm, "请核实进站率。", HybridIndex([]), rejected)
        assert row["failed"] and not row["report"]
        assert row["requests"] == (1 if arm == "A" else 2)
        assert row["tokens"] == row["requests"] * 48
        assert all(c["request"]["cache_prompt"] is False for c in row["calls"])
        if arm == "D":
            assert row["graph"] is None and "shadow" not in row


async def test_protocol_replay_fails_on_changed_question_calls_and_wall():
    q = "当前的日均客流？"

    async def valid(role, req):
        return reply('{"outcome":"abstained","answer":"证据不足。"}'), 0.001

    trial = await run_trial("A", q, HybridIndex([]), valid)
    assert not trial["failed"] and trial["outcome"] == "abstained"
    await replay_trial(q, "A", trial, HybridIndex([]))
    with pytest.raises(ValueError, match="输入"):
        await replay_trial(q + "更改", "A", trial, HybridIndex([]))
    tampered = deepcopy(trial)
    tampered["calls"][0]["response"]["usage"]["total_tokens"] += 1
    with pytest.raises(ValueError, match="用量"):
        await replay_trial(q, "A", tampered, HybridIndex([]))
    with pytest.raises(ValueError, match="时间"):
        await replay_trial(q, "A", {**trial, "wall_ms": 0}, HybridIndex([]))
    with pytest.raises(ValueError, match="图谱"):
        await replay_trial(q, "A", {**trial, "report": "改后内容"}, HybridIndex([]))


def test_select_gpu_by_actual_name_not_vulkan_ordinal():
    from scripts.local_llama import choose_device

    labels = [
        "Available devices:",
        " Vulkan0: Intel(R) Integrated Graphics (16000 MiB, 14000 MiB free)",
        " Vulkan1: NVIDIA GeForce RTX 5060 Laptop GPU (7899 MiB, 7000 MiB free)",
    ]
    assert choose_device(labels, "auto") == (
        "Vulkan1",
        "Vulkan1: NVIDIA GeForce RTX 5060 Laptop GPU",
    )
    assert (
        choose_device(labels[1:2] + [labels[2].replace("Vulkan1", "Vulkan2")], "auto")[0]
        == "Vulkan2"
    )
    assert choose_device(labels, "Vulkan0")[0] == "Vulkan0"
    with pytest.raises(ValueError, match="NVIDIA"):
        choose_device(labels[:2], "auto")
    assert choose_device([], "none") == ("none", "CPU")


def test_service_counts_timestamp_and_build_must_agree():
    from datetime import datetime, timezone

    from backend.eval.v3.archive import check_response

    trial_time = datetime(2024, 5, 1, tzinfo=timezone.utc)
    response = {
        "system_fingerprint": "b1234-abcdef",
        "object": "chat.completion",
        "created": int(trial_time.timestamp()),
        "timings": {"prompt_n": 5, "cache_n": 0, "predicted_n": 2},
        "usage": {
            "prompt_tokens": 5,
            "completion_tokens": 2,
            "prompt_tokens_details": {"cached_tokens": 0},
        },
    }
    check_response(response, "commit abcdef", trial_time, trial_time)
    for wrong in [
        {"created": 0},
        {"system_fingerprint": "b1234-aabbcc"},
        {"timings": {**response["timings"], "predicted_n": 5}},
    ]:
        with pytest.raises(ValueError, match="指纹"):
            check_response({**response, **wrong}, "commit abcdef", trial_time, trial_time)
