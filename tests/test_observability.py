"""用最小事件仓库独立验证 Trace 的序号、嵌套、取消和脱敏。"""

import asyncio
import json
from datetime import datetime, timedelta

import pytest

from backend.observability import TraceRecorder


class Store:
    def __init__(self):
        self.events = []

    def append_event(self, trace_id, event):
        assert event["trace_id"] == trace_id
        row = {**event, "seq": len(self.events) + 1}
        self.events.append(row)
        return row


def test_span_snapshots_metadata_and_counts():
    store = Store()
    trace = TraceRecorder("test", store)
    fields = {"queries": ["RRF"]}
    with trace.span("hybrid", "Researcher", fields, kind="tool") as span:
        fields["queries"].append("later")
        signal = trace.emit("retry", attempt=2)
        span.finish(
            output=["kb1"],
            prompt_tokens=5,
            completion_tokens=8,
            cost_usd=0.003,
            retries=1,
            source_ids=["kb1"],
        )
    assert [row["kind"] for row in store.events] == ["span_start", "retry", "span_end"]
    assert signal["seq"] == 2
    assert signal["data"]["span_id"] == span.span_id
    assert datetime.fromisoformat(signal["at"]).utcoffset() == timedelta(0)
    start, _, end = [row["data"] for row in store.events]
    assert start["parent_id"] is None and start["status"] == "running"
    assert end["inputs"] == start["inputs"] == {"queries": ["RRF"]}
    assert end["status"] == "ok" and end["kind"] == "tool"
    assert end["output"] == end["source_ids"] == ["kb1"]
    assert end["prompt_tokens"] + end["completion_tokens"] == 13
    assert end["cost_usd"] == 0.003 and end["retries"] == 1
    assert 0 <= end["duration_ms"] <= store.events[-1]["elapsed_ms"]


def test_parallel_workers_inherit_parent_not_each_other():
    trace = TraceRecorder("run", Store())

    async def worker(name):
        with trace.span(name, "Researcher") as child:
            await asyncio.sleep(0)
            with trace.span("search", name, kind="tool") as tool:
                await asyncio.sleep(0)
                assert trace.emit("hit")["data"]["span_id"] == tool.span_id
                assert tool.parent_id == child.span_id
            assert trace.emit("done")["data"]["span_id"] == child.span_id
            return child

    async def run():
        with trace.span("plan", "Planner") as parent:
            a, b = await asyncio.gather(worker("a"), worker("b"))
            assert a.parent_id == b.parent_id == parent.span_id
            assert a.span_id != b.span_id
            assert trace.emit("join")["data"]["span_id"] == parent.span_id
        assert "span_id" not in trace.emit("completed")["data"]

    asyncio.run(run())


@pytest.mark.parametrize(
    "error,status", [(ValueError, "error"), (asyncio.CancelledError, "cancelled")]
)
def test_failure_closes_once_reraises_and_redacts(error, status):
    store = Store()
    trace = TraceRecorder("failure", store)
    with pytest.raises(error, match="sensitive"):
        with trace.span("web", "Researcher", {"X-API-KEY": "sensitive"}) as span:
            trace.emit(
                "call",
                args=[{"authorization": "sensitive", "reasoning_content": "sensitive"}],
                url="https://example.com?api_key=sensitive&limit=2",
                header="Bearer sensitive",
            )
            span.finish(output="sensitive", pending="sensitive", retries=2)
            raise error("sensitive")
    assert "sensitive" not in json.dumps(store.events)
    assert [row["kind"] for row in store.events].count("span_end") == 1
    end = store.events[-1]["data"]
    assert end["status"] == status and end["error_type"] == error.__name__
    assert end["retries"] == 2
    assert "span_id" not in trace.emit("failed")["data"]
