import json

import pytest

from backend.core.context import ContextWindow
from backend.llm import estimate_tokens
from backend.models import Hit


def observation(chunk_id: str, text: str) -> Hit:
    return Hit(
        chunk_id=chunk_id,
        doc_id="doc",
        topic="rag",
        title="混合检索",
        paragraph=1,
        published_at="2026-01-01",
        authority=0.9,
        url="",
        source="单测",
        text=text,
    )


def check_budget(window: ContextWindow):
    payload = json.dumps(window.render(), ensure_ascii=False, separators=(",", ":"))
    assert estimate_tokens(payload) == window.tokens <= window.budget
    assert window.retained_ids == [row["chunk_id"] for row in window.render()]


def test_rolling_summary_keeps_source_and_key_fact_without_modifying_raw_hit():
    window = ContextWindow(256)
    old = observation("rag:p1", "背景" * 60 + "。漏检率为 2.9%。这组实验不能外推。")
    new = observation("rag:p2", "最新的完整证据" * 20)
    window.add([old])
    assert window.compressions == 0
    assert window.render()[0]["text"] == old.text
    window.add([new])
    check_budget(window)
    assert window.compressions == 1
    assert window.render() == [
        {"chunk_id": "rag:p1", "text": "漏检率为 2.9%。", "summary": True},
        {"chunk_id": "rag:p2", "text": new.text},
    ]
    assert old.text.startswith("背景")


def test_snapshot_is_independent_and_duplicate_chunks_are_idempotent():
    window = ContextWindow(256)
    hit = observation("source:p1", "引用位置明确")
    window.add([hit, hit])
    window.render()[0]["text"] = "篡改"
    window.add([observation(hit.chunk_id, "同编号替换")])
    assert window.render() == [{"chunk_id": hit.chunk_id, "text": hit.text}]
    assert window.compressions == 0
    check_budget(window)


def test_eviction_keeps_latest_and_never_truncates_id():
    window = ContextWindow(256)
    hits = [observation(f"doc:p{i}", "待核查的证据" * 20) for i in range(100)]
    window.add(hits)
    check_budget(window)
    assert window.retained_ids[-1] == "doc:p99"
    assert window.render()[-1]["text"] == hits[-1].text
    assert "doc:p0" not in window.retained_ids
    before = window.render()
    window.add([hits[0], observation("长" * 4000, "极端标识符")])
    assert window.render() == before
    check_budget(window)


@pytest.mark.parametrize("budget", [1, 256, 1800, 32000])
def test_compact_json_cost_includes_escaping_and_oversized_observations(budget):
    window = ContextWindow(budget)
    check_budget(window)
    for i, text in enumerate(['\\\n"\t✨' * 4000, "量" * 36000 + "延迟降低 12.8 ms", "A" * 140000]):
        window.add([observation(f"id-{i}", text)])
        check_budget(window)
        if budget >= 256:
            assert window.retained_ids[-1] == f"id-{i}"
            if i == 1:
                assert "12.8 ms" in window.render()[-1]["text"]


def test_invalid_budget():
    with pytest.raises(ValueError):
        ContextWindow(0)
