"""负例只给回放器提供虚构的小消息。不需要 Git 历史、网络或 GPU。"""

from copy import deepcopy

import pytest

from scripts.check_blind_isolation import next_reply, trial_digest, trials


def message(value: str):
    return {
        "role": "Researcher",
        "request": {
            "messages": [{"role": "user", "content": value}],
            "temperature": 0,
        },
        "response": {"id": value},
        "wall_ms": 1.2,
        "blocks": [],
    }


def test_replay_responses_are_single_use_and_match_parallel_requests():
    a, b = message("a"), message("b")
    pending = [a, b]
    assert next_reply(pending, b["role"], b["request"]) == [b["response"], b["wall_ms"]]
    with pytest.raises(ValueError):
        next_reply(pending, b["role"], b["request"])
    assert next_reply(pending, a["role"], a["request"]) == [a["response"], a["wall_ms"]]
    assert pending == []


@pytest.mark.parametrize("field", ["role", "prompt", "temperature"])
def test_mismatch_withholds_answer_and_does_not_consume_call(field):
    a = message("a")
    call = deepcopy(a)
    if field == "role":
        call["role"] = "Writer"
    elif field == "prompt":
        call["request"]["messages"][0]["content"] += " "
    else:
        call["request"]["temperature"] = 0.1
    pending = [a]
    with pytest.raises(ValueError, match="停止提供回包"):
        next_reply(pending, call["role"], call["request"])
    assert pending == [a]


def test_fingerprint_keeps_all_decisions_but_not_replay_wall_time():
    a, b = message("a"), message("b")
    raw = {"wall_ms": 30, "calls": [a, b], "failed": False, "graph": {"labels": ["VERIFIED"]}}
    value = trial_digest(raw)
    assert value == trial_digest({**raw, "wall_ms": 27, "calls": [b, a]})
    for changes in (
        {"failed": True},
        {"graph": {"labels": ["INSUFFICIENT"]}},
        {"calls": [a, b, a]},
        {"calls": [a, {**b, "blocks": ["retry"]}]},
        {"calls": [a, {**b, "wall_ms": 0}]},
    ):
        assert trial_digest({**raw, **changes}) != value


def test_does_not_allow_replacing_an_arm():
    with pytest.raises(ValueError, match="四次独立运行"):
        list(trials([{"order": list("ABDD")}]))
