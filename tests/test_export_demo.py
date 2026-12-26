"""公开演示不得混入本地历史、凭据或伪造的事件。"""

import json

import pytest

from backend.examples import EXAMPLES
from backend.llm import LLMConfig
from scripts.export_demo import _encode, export_demo


async def test_export_replays_are_complete_and_isolated(tmp_path, monkeypatch):
    def forbid_env(*args, **kwargs):
        pytest.fail("录制不应读取真实模型配置")

    monkeypatch.setattr(LLMConfig, "from_env", forbid_env)
    untouched = tmp_path / "eval.json"
    untouched.write_bytes(b"{}")
    await export_demo(tmp_path)
    await export_demo(tmp_path, check=True)
    assert untouched.read_bytes() == b"{}"

    def read(key):
        return json.loads((tmp_path / f"{key}.json").read_bytes())

    corpus = read("corpus")
    manifest = read("manifest")
    assert len(manifest["examples"]) == len(EXAMPLES) == 5
    assert manifest["documents"] == len(corpus["documents"]) >= 45
    assert manifest["chunks"] == corpus["chunks"]
    assert len(read("tools")["tools"]) == 4
    traces = [read(key) for key, _, _ in EXAMPLES]
    assert len({t["run"]["trace_id"] for t in traces}) == len(EXAMPLES)
    for trace in traces:
        events = trace["events"]
        assert trace["run"]["usage"]["context_budget"] == 760
        assert events[-1]["data"]["state"] == "COMPLETED"
        assert sum(e["kind"] == "refine" for e in events) == trace["run"]["reflections"]
        assert [e["data"]["citations"] for e in events if e["kind"] == "sources"] == [
            trace["run"]["citations"]
        ]

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(_encode({**manifest, "chunks": -1}), encoding="utf-8")
    with pytest.raises(ValueError, match="过期"):
        await export_demo(tmp_path, check=True)
    manifest_path.write_text(_encode(manifest), encoding="utf-8")

    path = tmp_path / f"{EXAMPLES[0][0]}.json"
    # 即便报告与流式正文相互吻合，也要发现旧版本的观察窗口与损坏的调用关系。
    first = traces[0]
    start = next(
        e["data"]
        for e in first["events"]
        if e["kind"] == "span_start" and e["data"]["kind"] == "tool"
    )
    parent = start["parent_id"]
    start["parent_id"] = "missing"
    path.write_text(_encode(first), encoding="utf-8")
    with pytest.raises(ValueError, match="调用树"):
        await export_demo(tmp_path, check=True)
    start["parent_id"] = parent

    compression = next(e["data"] for e in first["events"] if e["kind"] == "compression")
    compression["retained_ids"].append("unknown")
    path.write_text(_encode(first), encoding="utf-8")
    with pytest.raises(ValueError, match="过期"):
        await export_demo(tmp_path, check=True)
    compression["retained_ids"].pop()

    traces[0]["events"].pop()
    path.write_text(_encode(traces[0]), encoding="utf-8")
    with pytest.raises(ValueError, match="轨迹"):
        await export_demo(tmp_path, check=True)


@pytest.mark.parametrize(
    "leak",
    [
        {"api_key": "do-not-ship"},
        {"headers": {"Authorization": "secret"}},
        {"notes": r"D:\local\secret.env"},
        {"notes": "/home/demo/testing.json"},
    ],
)
def test_private_data_blocks_publication(leak):
    with pytest.raises(ValueError, match="凭据"):
        _encode({"event": leak})
