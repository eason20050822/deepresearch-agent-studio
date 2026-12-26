"""不依赖本机密钥或公共网络。真实分支完整经过 HTTPX 编解码。"""

import asyncio
import json

import httpx
import pytest

from backend.llm import LLMClient, LLMConfig, LLMError, estimate_tokens
from backend.llm import config as config_module


def real_client(handler, **options):
    config = LLMConfig(api_key="mock-only-key", **options)
    return LLMClient(config, transport=httpx.MockTransport(handler))


def never(*args):
    pytest.fail("不应进入此分支")


def completion(content, **extra):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}], **extra})


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setattr(config_module, "_ENV_PATH", path)
    for name in ["OPENAI_API_KEY", "OPENAI_BASE_URL", *config_module._VARS.values()]:
        monkeypatch.delenv(name, raising=False)
    return path


async def test_auto_and_forced_offline_never_call_provider(isolated_env):
    for cfg in [LLMConfig.from_env(), LLMConfig(mode="offline", api_key="mock-only-key")]:
        client = LLMClient(cfg, httpx.MockTransport(never))
        first = await client.complete("Planner", {"question": "研究"}, lambda: {"tasks": [1]})
        second = await client.complete("Planner", {"question": "研究"}, lambda: {"tasks": [1]})
        assert first == second
        assert first.data == {"tasks": [1]}
        assert first.mode == "offline" and first.estimated and first.cost_usd == 0
        assert first.total_tokens > first.completion_tokens > 0
    assert estimate_tokens("") == 0 and estimate_tokens("ABCD检索") == 3


def test_endpoint_and_key_stay_paired(isolated_env, monkeypatch):
    isolated_env.write_text(
        "OPENAI_API_KEY=private-demo\nOPENAI_BASE_URL=https://gateway.example/a/v1\n"
        "OPENAI_MODEL=demo\nLLM_TIMEOUT_S=15\nLLM_INPUT_PRICE_PER_MILLION=2",
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENAI_BASE_URL", "https://unrelated.example")
    cfg = LLMConfig.from_env(api_key="", model=None, input_price_per_million=0)
    assert cfg.base_url == "https://gateway.example/a/v1" and cfg.resolved_mode == "real"
    assert cfg.model == "demo" and cfg.timeout_s == 15 and cfg.input_price_per_million == 0
    assert "private-demo" not in repr(cfg) and "api_key" not in cfg.model_dump()
    assert LLMConfig.from_env(base_url=cfg.base_url + "/").resolved_mode == "real"
    other = "https://gateway.example/b/v1"
    assert not LLMConfig.from_env(base_url=other).api_key
    with pytest.raises(ValueError, match="API Key") as exc:
        LLMConfig.from_env(mode="real", base_url=other)
    assert "private-demo" not in str(exc.value)
    own = LLMConfig.from_env(mode="real", base_url=other, api_key="own-key")
    assert own.api_key.get_secret_value() == "own-key"
    monkeypatch.setenv("OPENAI_API_KEY", "process-key")
    assert LLMConfig.from_env().base_url == "https://unrelated.example"
    # 页面的临时密钥不能被默默发往宿主机已有的其他网关。
    assert LLMConfig.from_env(api_key="temporary-key").base_url == "https://api.openai.com/v1"


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/v1",
        "http://localhost.example.com/v1",
        "file:///tmp",
        "https://x:y@example.com/v1",
        "https://example.com/v1?key=abc",
        "https://x/v1#x",
    ],
)
def test_reject_unsafe_endpoint(url):
    with pytest.raises(ValueError):
        LLMConfig(base_url=url)


async def test_chat_request_and_usage():
    def handler(request):
        assert request.url == "https://gateway.example/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer mock-only-key"
        body = json.loads(request.content)
        assert body["model"] == "demo" and body["response_format"] == {"type": "json_object"}
        system, user = body["messages"]
        assert "Planner" in system["content"] and "拆解" in system["content"]
        assert json.loads(user["content"]) == {"question": "语料"}
        return completion('{"tasks":[]}', usage={"prompt_tokens": 100, "completion_tokens": 50})

    client = real_client(
        handler,
        model="demo",
        base_url="https://gateway.example/v1/",
        input_price_per_million=1,
        output_price_per_million=4,
    )
    reply = await client.complete("Planner", {"question": "语料"}, never, system="拆解")
    assert reply.data == {"tasks": []}
    assert reply.mode == "real" and not reply.estimated
    assert reply.total_tokens == 150 and reply.cost_usd == pytest.approx(0.0003)


async def test_local_no_key_compatibility_fallback():
    requests = []

    def handler(request):
        assert "Authorization" not in request.headers
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(400, text="unsupported response_format")
        return completion('```json\n{"accepted":true}\n```')

    cfg = LLMConfig(mode="real", base_url="http://127.0.0.1:11434/v1", model="local")
    result = await LLMClient(cfg, httpx.MockTransport(handler)).complete("Critic", {}, never)
    assert len(requests) == 2 and "response_format" not in requests[1]
    assert result.data == {"accepted": True} and result.estimated


@pytest.mark.parametrize("status", [302, 401, 429, 503])
async def test_error_hides_upstream_data_and_does_not_follow_redirects(status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            status, text="mock-only-key", headers={"Location": "https://elsewhere.example"}
        )

    with pytest.raises(LLMError, match=f"HTTP {status}") as exc:
        await real_client(handler).complete("Writer", {}, never)
    assert "mock-only-key" not in str(exc.value) and len(calls) == 1


@pytest.mark.parametrize("content", [None, "[]", "bad SECRET", '{"x": NaN}'])
async def test_invalid_reply_is_not_treated_as_offline_success(content):
    with pytest.raises(LLMError, match="JSON") as exc:
        await real_client(lambda req: completion(content)).complete("Writer", {}, never)
    assert "SECRET" not in str(exc.value)


async def test_deadline_bounds_whole_call():
    async def handler(request):
        await asyncio.sleep(1)
        return completion("{}")

    with pytest.raises(LLMError, match="超时"):
        await real_client(handler, timeout_s=0.01).complete("Writer", {}, never)


async def test_suspicious_usage_does_not_overflow_cost():
    usage = {"prompt_tokens": 10**400, "completion_tokens": 7}
    client = real_client(lambda _: completion("{}", usage=usage), input_price_per_million=2)
    reply = await client.complete("Planner", {}, never)
    assert reply.estimated and reply.completion_tokens == 7
    assert 0 < reply.cost_usd < 1


async def test_oversized_body_is_rejected():
    client = real_client(lambda _: completion("x" * (2 * 1024 * 1024)))
    with pytest.raises(LLMError, match="大小"):
        await client.complete("Writer", {}, never)
