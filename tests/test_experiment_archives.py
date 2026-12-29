"""发布页的独立档案必须与论文检索和回环实测的记录完全一致。"""

import json
from collections import Counter

import httpx
import pytest

from backend.eval.real_eval import ARMS, CONTROL_ARMS, CONTROL_RESULT, RESULT, verify_archive
from backend.eval.real_protocol import SAMPLE
from backend.eval.run_benchmark import ROOT
from backend.eval.run_hop_ablation import OUTPUT
from scripts.export_demo import DEFAULT, _encode


@pytest.mark.parametrize(
    ("name", "path"), [("hop", OUTPUT), ("real", RESULT), ("control", CONTROL_RESULT)]
)
def test_public_experiment_is_identical_and_safe(name, path):
    data = json.loads((ROOT / path).read_bytes())
    public = (DEFAULT / f"{name}.json").read_text(encoding="utf-8")
    assert public == _encode(data)
    assert len(data["cases"]) == len({c["id"] for c in data["cases"]}) == 12


@pytest.mark.parametrize(("path", "arms"), [(RESULT, ARMS), (CONTROL_RESULT, CONTROL_ARMS)])
async def test_entire_real_run_is_replayable_without_requests(monkeypatch, path, arms):
    def forbid_network(*args, **kwargs):
        pytest.fail("档案复核不得请求推理端点")

    monkeypatch.setattr(httpx.AsyncClient, "send", forbid_network)
    monkeypatch.setattr(httpx.Client, "send", forbid_network)
    data = json.loads((ROOT / path).read_bytes())
    await verify_archive(data)
    assert data["server"]["host"] == "127.0.0.1"
    assert data["model"]["bytes"] == 4683073536
    assert [c["id"] for c in data["cases"]] == list(SAMPLE)
    for arm in arms:
        rows = [r[arm] for r in data["cases"]]
        calls = [c for r in rows for c in r["calls"]]
        roles = Counter(c["role"] for c in calls)
        assert set(roles) == (
            {"Direct"}
            if arm == "direct"
            else {
                "Planner",
                "Researcher",
                "Critic",
                "Writer",
            }
        )
        assert len(calls) == data["summary"][arm]["requests"]
        assert all(
            c["response"]["system_fingerprint"] in data["server"]["version"]
            or c["response"]["system_fingerprint"].split("-")[-1] in data["server"]["version"]
            for c in calls
        )
        assert all(c["request"]["cache_prompt"] is False for c in calls)
        assert (
            sum(c["response"]["usage"]["total_tokens"] for c in calls)
            == data["summary"][arm]["tokens"]
        )
        assert all(c["request"]["messages"][0]["role"] == "system" for c in calls)
        assert all(c["request"]["messages"][1]["role"] == "user" for c in calls)


def test_control_is_a_separate_live_batch_with_no_copied_responses():
    def response_ids(path):
        rows = json.loads((ROOT / path).read_bytes())["cases"]
        return {
            c["response"]["id"] for row in rows for arm in row["order"] for c in row[arm]["calls"]
        }

    assert not response_ids(RESULT).intersection(response_ids(CONTROL_RESULT))
    primary = json.loads((ROOT / RESULT).read_bytes())
    control = json.loads((ROOT / CONTROL_RESULT).read_bytes())
    for earlier, paired in zip(primary["cases"], control["cases"], strict=True):
        assert (earlier["id"], earlier["question"]) == (paired["id"], paired["question"])
        for arm in ARMS:
            for field in ("score", "report", "tokens"):
                assert paired[arm][field] == earlier[arm][field]
        baseline = paired["harness"]
        row = paired["pinned"]
        assert baseline["reviews"][0] == row["reviews"][0]
        assert [s for s in baseline["searches"] if s["round"] == 0] == [
            s for s in row["searches"] if s["round"] == 0
        ]
        assert row["host_queries"] == sorted(q[:400] for qs in row["refinements"] for q in qs)
        for call in row["calls"]:
            if call["role"] == "Researcher":
                task = json.loads(call["request"]["messages"][1]["content"])
                # 保留取证后的模型选段。已经确定的查询不再请求模型复制一次。
                assert not task["correction"] or task["used"]
