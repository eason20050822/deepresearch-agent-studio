"""用小型异步处理器验证熔断状态与调用记录，不触网。"""

import asyncio
import json

import pytest
from pydantic import BaseModel, Field

from backend.observability import TraceRecorder
from backend.storage import Repository
from backend.tools.registry import ToolRegistry


class Args(BaseModel):
    n: int = Field(ge=0, le=10)


async def echo(args: Args):
    return {"n": args.n}


@pytest.fixture
def store():
    repo = Repository(":memory:")
    yield repo
    repo.close()


async def test_single_schema_for_discovery_and_validation():
    registry = ToolRegistry(failure_threshold=1)
    registry.register("echo", "回显", Args, echo)
    with pytest.raises(ValueError):
        registry.register("echo", "覆盖", Args, echo)
    schema = registry.list_tools()[0]["inputSchema"]
    assert schema["properties"]["n"]["maximum"] == 10
    assert not schema["additionalProperties"]
    assert (await registry.call("other", {})).error == "unknown_tool"
    for invalid in [{}, {"n": 11}, {"n": 1, "extra": "unexpected"}]:
        result = await registry.call("echo", invalid)
        assert result.attempts == result.retries == 0 and result.error == "invalid_arguments"
    assert (await registry.call("echo", {"n": 1})).data == {"n": 1}


async def test_domain_errors_do_not_retry_or_trigger_fallback():
    async def divide(args: Args):
        if args.n == 0:
            raise ValueError("不允许除零")
        return {"ratio": 1 / args.n}

    registry = ToolRegistry(failure_threshold=1)
    registry.register("divide", "倒数", Args, divide, fallback=echo)
    invalid = await registry.call("divide", {"n": 0})
    assert not invalid.ok and invalid.error == "domain_error" and invalid.attempts == 1
    assert (await registry.call("divide", {"n": 2})).data == {"ratio": 0.5}


async def test_retry_delay_fresh_parameters_and_sanitized_trace(store):
    calls = 0

    async def unstable(args: Args):
        nonlocal calls
        calls += 1
        if calls <= 2:
            args.n += 1
            raise ConnectionError("sensitive")
        return await echo(args)

    registry = ToolRegistry(TraceRecorder("retry", store), backoff_s=0.001)
    registry.register("web", "检索", Args, unstable)
    result = await registry.call("web", {"n": 4})
    assert result.ok and result.attempts == 3 and result.retries == 2
    assert result.data == {"n": 4} and not result.degraded
    await registry.call("web", {"api_key": "sensitive"})
    events = store.events("retry")
    assert "sensitive" not in json.dumps(events)
    retries = [e["data"] for e in events if e["kind"] == "retry"]
    assert [(e["attempt"], e["delay_ms"]) for e in retries] == [(2, 1), (3, 2)]
    end = [e["data"] for e in events if e["kind"] == "span_end"][0]
    assert end["output"] == {"n": 4} and end["retries"] == 2 and end["status"] == "ok"


async def test_timeout_opens_only_one_tool_and_bounds_fallback():
    async def hang(_):
        await asyncio.Event().wait()

    registry = ToolRegistry(failure_threshold=1, timeout_s=0.01)
    registry.register("web", "检索", Args, hang, fallback=echo)
    registry.register("slow", "不可用", Args, hang, fallback=hang)
    registry.register("kb", "本地", Args, echo)
    first = await registry.call("web", {"n": 3})
    assert first.ok and first.degraded and first.error == "timeout" and first.attempts == 1
    second = await registry.call("web", {"n": 3})
    assert second.ok and second.error == "circuit_open" and second.attempts == 0
    assert (await registry.call("kb", {"n": 3})).ok
    failure = await registry.call("slow", {"n": 1})
    assert not failure.ok and failure.error == "fallback_failed"


async def test_only_one_half_open_probe_and_cancellation_releases_slot(store):
    started = asyncio.Event()
    approved = asyncio.Event()
    calls = 0

    async def recovering(args: Args):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError
        started.set()
        await approved.wait()
        return await echo(args)

    registry = ToolRegistry(TraceRecorder("probe", store), failure_threshold=1, cooldown_s=0)
    registry.register("web", "检索", Args, recovering, fallback=echo)
    assert (await registry.call("web", {"n": 0})).degraded
    probe = asyncio.create_task(registry.call("web", {"n": 1}))
    await asyncio.wait_for(started.wait(), timeout=1)
    others = await asyncio.gather(*(registry.call("web", {"n": i}) for i in range(2, 7)))
    assert calls == 2 and all(item.error == "circuit_open" for item in others)
    probe.cancel()
    with pytest.raises(asyncio.CancelledError):
        await probe
    approved.set()
    assert not (await registry.call("web", {"n": 8})).degraded
    assert (await registry.call("web", {"n": 9})).ok
    events = store.events("probe")
    states = [e["data"]["state"] for e in events if e["kind"] == "circuit"]
    assert states == ["open", "half_open", "half_open", "closed"]
    assert any(e["data"].get("status") == "cancelled" for e in events)


async def test_late_success_from_an_old_generation_cannot_reset_breaker():
    started, release = asyncio.Event(), asyncio.Event()

    async def race(args: Args):
        if args.n == 0:
            started.set()
            await release.wait()
            return {"late": True}
        raise OSError

    registry = ToolRegistry(failure_threshold=1)
    registry.register("web", "检索", Args, race)
    old = asyncio.create_task(registry.call("web", {"n": 0}))
    await asyncio.wait_for(started.wait(), timeout=1)
    assert not (await registry.call("web", {"n": 1})).ok
    release.set()
    assert (await old).ok
    assert (await registry.call("web", {"n": 2})).error == "circuit_open"


async def test_failed_probe_reopens_without_spending_another_retry_budget(store):
    async def unavailable(_):
        raise OSError

    registry = ToolRegistry(
        TraceRecorder("reopen", store), failure_threshold=2, backoff_s=0, cooldown_s=0
    )
    registry.register("web", "检索", Args, unavailable, fallback=echo)
    first = await registry.call("web", {"n": 1})
    probe = await registry.call("web", {"n": 1})
    assert first.attempts == 2 and first.retries == 1
    assert probe.attempts == 1 and probe.retries == 0 and probe.degraded
    states = [e["data"]["state"] for e in store.events("reopen") if e["kind"] == "circuit"]
    assert states == ["open", "half_open", "open"]
