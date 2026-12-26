"""固定 HTTP 响应覆盖实际网络适配器。不会访问外网或读取本机密钥。"""

import json
from urllib.parse import parse_qs

import httpx
import pytest

from backend.tools import web


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "_ENV", tmp_path / ".env")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)


async def test_tavily_bearer_dedup_dates_and_ids(monkeypatch):
    web._ENV.write_text("TAVILY_API_KEY=file-key", encoding="utf-8")
    monkeypatch.setenv("TAVILY_API_KEY", "process-key")

    def reply(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.tavily.com/search"
        assert request.headers["authorization"] == "Bearer process-key"
        assert b"process-key" not in request.content
        assert json.loads(request.content)["max_results"] == 2
        row = {
            "title": "实验 <b>摘要</b>",
            "content": "<i>无</i>脚本<script>bad</script>",
            "url": "https://example.org/a",
            "published_date": "Tue, 11 Mar 2025 17:00:00 GMT",
        }
        return httpx.Response(
            200,
            json={
                "results": [
                    None,
                    row,
                    {**row, "url": "https://example.org/a#title"},
                    {**row, "url": "https://example.org/leak", "content": "process-key"},
                    {**row, "url": "https://example.org/b", "published_date": "2025-12-12"},
                ]
            },
        )

    transport = httpx.MockTransport(reply)
    hits = await web.live_search("hello", 2, transport=transport)
    assert hits == await web.live_search("hello", 2, transport=transport)
    assert [h.published_at for h in hits] == ["2025-03-11", "2025-12-12"]
    assert hits[0].text == "无脚本" and hits[0].title == "实验 摘要"
    assert hits[0].chunk_id != hits[1].chunk_id


async def test_duckduckgo_nested_markup_redirect_and_unsafe_results():
    html = """
        <a class="result__a" href="//duckduckgo.com/l/?uddg=javascript%3Aalert%281%29">X</a>
        <a class="result__snippet">unsafe</a>
        <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.net%2Fa">A &amp; B</a>
        <a class="x result__snippet">有 <b>加粗</b> 的文本。<script>bad()</script></a>
        <a class="result__a" href="https://example.org/">C</a>
        <div class="result__snippet">extra</div>
    """

    def reply(request):
        assert str(request.url) == "https://html.duckduckgo.com/html/"
        assert "authorization" not in request.headers
        assert parse_qs(request.content.decode()) == {"q": ["人工智能"]}
        return httpx.Response(200, text=html)

    hits = await web.live_search("人工智能", 1, transport=httpx.MockTransport(reply))
    assert len(hits) == 1
    hit = hits[0]
    assert hit.url == "https://example.net/a" and hit.title == "A & B"
    assert hit.text == "有 加粗 的文本。" and hit.source == "example.net"
    assert hit.published_at == "日期未标注"


@pytest.mark.parametrize(
    "url",
    [
        "data:text/html,test",
        "javascript:alert(1)",
        "file:///C:/bad",
        "ftp://a.b/",
        "https://user:pass@a.b",
        "https://bad:100000",
        "https://[oops",
        "https://a.b/\nb",
        "https://a.b\\test",
        "://example.net/a",
        None,
    ],
)
def test_malformed_links(url):
    assert web._link(url) is None


@pytest.mark.parametrize(
    "status,body",
    [
        (302, b""),
        (429, b"file-key"),
        (200, b"not-json"),
        (200, b" " * (web._MAX_BYTES + 1)),
    ],
)
async def test_failures_never_follow_redirects_or_expose_secrets(status, body):
    web._ENV.write_text("TAVILY_API_KEY=file-key", encoding="utf-8")
    requests = []

    def reply(request):
        requests.append(request)
        return httpx.Response(status, content=body, headers={"Location": "https://example.net/"})

    with pytest.raises(ConnectionError, match="联网检索不可用") as exc:
        await web.live_search("hello", 2, transport=httpx.MockTransport(reply))
    assert "file-key" not in str(exc.value)
    assert len(requests) == 1 and requests[0].headers["authorization"] == "Bearer file-key"


async def test_empty_and_malformed_results_are_not_evidence():
    def reply(request):
        return httpx.Response(200, text="<html>无结果或网络验证</html>")

    assert await web.live_search("hello", 3, transport=httpx.MockTransport(reply)) == []
    assert web._clean("<style>style</style>&lt;iframe&gt;", 100) == "＜iframe＞"
    assert web._published("non-date") == "日期未标注"


async def test_network_timeout_is_retryable():
    def reply(request):
        raise httpx.ReadTimeout("upstream error")

    with pytest.raises(ConnectionError, match="联网检索不可用"):
        await web.live_search("hello", 1, transport=httpx.MockTransport(reply))
