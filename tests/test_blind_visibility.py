"""实测日志中的段落流转与可见性。禁止从最后的回答反推 Writer 看到什么。"""

import json

import pytest

from scripts.blind_visibility import by_reference
from scripts.export_demo import DEFAULT


@pytest.fixture(scope="module")
def study():
    return json.loads((DEFAULT / "blind.json").read_bytes())


def test_lookup_every_input_and_accepted_field(study):
    logs = json.loads((DEFAULT / "blind-calls.json").read_bytes())["calls"]
    requests = 0
    for row in study["cases"]:
        for arm, view in row["visibility"].items():
            calls = logs[row["id"]][arm]
            positions = [n for indices in view["roles"].values() for n in indices]
            assert sorted(positions) == list(range(1, len(calls) + 1))
            requests += len(positions)
            for i, c in enumerate(calls, 1):
                role = c["role"]
                assert i in view["roles"][role]
                user = c["request"]["messages"][1]
                assert user["role"] == "user"
                body = json.loads(user["content"])
                output = c.get("accepted") or {}
                fields = {
                    **{
                        k: {item["chunk_id"] for item in body.get(k, [])}
                        for k in ("observations", "history", "claims")
                    },
                    "evidence": {item["id"] for item in body.get("evidence", [])},
                    "chosen": set(output.get("chunk_ids", [])),
                    "order": set(output.get("order", [])),
                    "summary": set((output.get("summary") or {}).get("refs", [])),
                    "conclusion": set((output.get("conclusion") or {}).get("refs", [])),
                }
                for field, expected in fields.items():
                    actual = {
                        ref for ref, steps in view["refs"].items() if i in steps.get(field, [])
                    }
                    assert actual == expected, (row["id"], arm, i, field)
    assert requests == study["requests"]


def test_visible_to_writer_and_credited_are_different_events(study):
    for a, rates in study["visibility_rates"].items():
        assert rates["cited"] == study["summary"]["arms"][a]["metrics"]["catch"]
        assert all(r["valid_draws"] == 5000 for r in rates.values())
        assert all(0 <= r["low"] <= r["estimate"] <= r["high"] <= 1 for r in rates.values())
        assert rates["observations"]["total"] == (0 if a == "A" else 16)
        assert rates["evidence"]["total"] == (0 if a == "A" else 13)
        assert rates["prose"]["total"] == (0 if a == "A" else 2)
    recovered = []
    for case in study["cases"]:
        visible = case["visibility"]["D"]["refs"]
        for fact in case["arms"]["D"]["score"]["facts"]:
            if fact["counter"] and fact["expressed"] and fact["cited"]:
                (ref,) = fact["matching_chunks"]
                if "evidence" not in visible[ref]:
                    recovered.append(case["id"])
                    assert set(visible[ref]) == {"observations", "history"}
    assert recovered == ["V01", "V09", "V13"]


def test_do_not_credit_an_id_mentioned_in_the_question_or_rejected_output():
    call = {
        "role": "Writer",
        "request": {
            "messages": [
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "question": "card01:p1:c1",
                            "evidence": [],
                        }
                    ),
                }
            ]
        },
        "response": {"choices": [{"message": {"content": "card01:p1:c1"}}]},
        "blocks": [{"code": "unknown_reference"}],
    }
    assert by_reference({"searches": [], "calls": [call]}, {})["refs"] == {}


@pytest.mark.parametrize("bad", ["text", "tool", "accepted"])
def test_refuse_mismatched_excerpt_or_impossible_selection(bad):
    ref = "card01:p1:c1"
    msg = {"evidence": [{"id": ref, "text": "other" if bad == "text" else "real"}]}
    call = {
        "role": "Writer",
        "request": {"messages": [{"role": "user", "content": json.dumps(msg)}]},
        "accepted": {"order": ["card02:p1:c1"], "summary": None, "conclusion": None},
    }
    trial = {"searches": [{"ok": bad != "tool", "hits": [ref]}], "calls": [call]}
    with pytest.raises(ValueError, match="未收到" if bad == "accepted" else "不一致"):
        by_reference(trial, {"card01": {"paragraphs": ["real"]}})
