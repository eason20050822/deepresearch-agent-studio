"""联网只访问两个固定的搜索端点。返回的是搜索摘要，不主动下载结果网页。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import date
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from dotenv import dotenv_values

from backend.models import Hit
from backend.tools.registry import ToolUnavailable

_ENV = Path(__file__).resolve().parents[2] / ".env"
_TAVILY = "https://api.tavily.com/search"
_DUCKDUCKGO = "https://html.duckduckgo.com/html/"
_MAX_BYTES = 512 * 1024


class _Results(HTMLParser):
    """DuckDuckGo HTML 中标题和摘要可以包含高亮标签，只保留可见文本。"""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []
        self.field = ""
        self.tag = ""

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        classes = (props.get("class") or "").split()
        if "result__a" in classes and tag == "a":
            self.rows.append({"url": props.get("href"), "title": "", "content": ""})
            self.tag, self.field = tag, "title"
        elif "result__snippet" in classes and self.rows:
            self.tag, self.field = tag, "content"

    def handle_endtag(self, tag):
        if tag == self.tag:
            self.field = ""

    def handle_data(self, data):
        if self.field and not self.cdata_elem:
            self.rows[-1][self.field] += data


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data):
        if not self.cdata_elem:
            self.parts.append(data)


def _clean(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    parser = _Text()
    parser.feed(value[:4096])
    parser.close()
    # 经过 HTML 实体解码后仍可能出现形似标签的字符，不把它们传给 Markdown 解析器。
    plain = " ".join("".join(parser.parts).split())
    return plain.replace("<", "＜").replace(">", "＞")[:limit]


def _link(url: object) -> tuple[str, str] | None:
    """只展开 DuckDuckGo 自己的跳转参数，拒绝脚本、伪协议、用户凭证和坏端口。"""
    if not isinstance(url, str) or len(url) > 4096:
        return None
    try:
        parsed = urlsplit(url)
        if parsed.hostname in {"duckduckgo.com", "www.duckduckgo.com"} and parsed.path == "/l/":
            url = parse_qs(parsed.query).get("uddg", [""])[0]
            parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.port == 0
            or any(c.isspace() or not c.isprintable() or c in '\\<>"' for c in url)
        ):
            return None
        return parsed._replace(fragment="").geturl(), parsed.hostname
    except ValueError:
        return None


def _published(value: object) -> str:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            try:
                return parsedate_to_datetime(value).date().isoformat()
            except (TypeError, ValueError, OverflowError, IndexError):
                pass
    return "日期未标注"


def _hits(rows: list, top_k: int, key: str) -> list[Hit]:
    hits = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not (link := _link(row.get("url"))):
            continue
        url, host = link
        title = _clean(row.get("title"), 160)
        text = _clean(row.get("content"), 600)
        if not title or not text or url in seen or (key and key in url + title + text):
            continue
        seen.add(url)
        # 相同网址保留相同文档 ID，不同查询命中的摘要不同则另编片段 ID。
        doc_id = "web-" + hashlib.sha256(url.encode()).hexdigest()[:16]
        snippet = hashlib.sha256(text.encode()).hexdigest()[:12]
        hits.append(
            Hit(
                doc_id=doc_id,
                chunk_id=f"{doc_id}:{snippet}",
                topic="web",
                title=title,
                text=text,
                paragraph=1,
                url=url,
                source=host,
                published_at=_published(row.get("published_date")),
                authority=0.5,
                ranks={"web": len(hits) + 1},
            )
        )
        if len(hits) >= top_k:
            break
    return hits


async def _request(query: str, top_k: int, key: str, transport) -> list[Hit]:
    if key:
        endpoint = _TAVILY
        kwargs = {
            "headers": {"Authorization": f"Bearer {key}"},
            "json": {
                "query": query,
                "max_results": top_k,
                "search_depth": "basic",
                "include_published_date": True,
                "include_raw_content": False,
            },
        }
    else:
        endpoint = _DUCKDUCKGO
        kwargs = {"data": {"q": query}}
    async with httpx.AsyncClient(
        transport=transport,
        timeout=3,
        trust_env=False,
        follow_redirects=False,
        headers={"Accept-Encoding": "identity"},
    ) as client:
        async with client.stream("POST", endpoint, **kwargs) as response:
            # 授权失败、限流或验证页都不是可用的检索结果，立即停止本任务的联网尝试。
            if response.status_code in {202, 401, 403, 429}:
                raise ToolUnavailable("联网检索不可用")
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ConnectionError("不接受未经协商的压缩响应")
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > _MAX_BYTES:
                    raise ConnectionError("搜索响应超过大小上限")
                raw.extend(chunk)
    if key:
        body = json.loads(raw)
        rows = body.get("results") if isinstance(body, dict) else None
        return _hits(rows, top_k, key) if isinstance(rows, list) else []
    parser = _Results()
    parser.feed(raw.decode("utf-8", errors="replace"))
    parser.close()
    return _hits(parser.rows, top_k, key)


async def live_search(
    query: str, top_k: int, *, transport: httpx.AsyncBaseTransport | None = None
) -> list[Hit]:
    """仅在宿主授权后调用。单次检索的总时限小于工具上限，重试与降级由注册表统一管理。"""
    if not query.strip() or top_k < 1:
        return []
    try:
        key = (
            os.getenv("TAVILY_API_KEY")
            or dotenv_values(_ENV, encoding="utf-8-sig", interpolate=False).get("TAVILY_API_KEY")
            or ""
        ).strip()
        return await asyncio.wait_for(_request(query, min(top_k, 8), key, transport), timeout=4)
    except ToolUnavailable:
        raise
    except (
        httpx.HTTPError,
        OSError,
        asyncio.TimeoutError,
        ValueError,
        RecursionError,
        AssertionError,
    ):
        # 不向 Trace 透传第三方错误响应、请求头或异常对象。
        raise ConnectionError("联网检索不可用") from None
