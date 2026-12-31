"""FastAPI 本机入口。公开的 GitHub Pages 不运行这里的任何代码。"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import __version__
from backend.claims.manual import ResearchPacket, ReviewPacket, audit_packet, research_packet
from backend.examples import EXAMPLES
from backend.models import Contract, Plan, RunRequest
from backend.service import RunManager
from backend.storage import Repository
from backend.tools.catalog import build_registry

ROOT = Path(__file__).resolve().parents[1]


class Preference(Contract):
    value: str = Field(max_length=500, description="传入空字符串可清除偏好")


def create_app(
    db_path: str | Path | None = None,
    *,
    approval_timeout: float = 1800,
    stream_delay: float = 0.016,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = Repository(db_path or os.getenv("STUDIO_DB") or ROOT / "var/studio.sqlite3")
        manager = RunManager(store, approval_timeout=approval_timeout, stream_delay=stream_delay)
        app.state.manager = manager
        manager.recover()
        try:
            yield
        finally:
            await manager.shutdown()
            store.close()

    app = FastAPI(title="DeepResearch Studio", version=__version__, lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", "[::1]"]
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            f"http://{host}:{port}"
            for host in ("localhost", "127.0.0.1")
            for port in (5173, 4173, 8000)
        ],
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "Last-Event-ID"],
    )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError):
        # 默认的 422 可能回显原始请求（包括 API Key），这里只返回字段路径。
        paths = [".".join(map(str, error["loc"])) for error in exc.errors()[:4]]
        return JSONResponse(
            status_code=422, content={"detail": f"参数格式不正确（{', '.join(paths)}）"}
        )

    def manager() -> RunManager:
        return app.state.manager

    def get_snapshot(trace_id: str) -> dict:
        snapshot = manager().repository.get_run(trace_id)
        if snapshot is None:
            raise HTTPException(404, "研究任务不存在")
        return snapshot

    @app.get("/api/health")
    async def health():
        index = manager().engine.index
        return {
            "ok": True,
            "version": __version__,
            "documents": len(index.documents),
            "chunks": len(index.chunks),
            "active": len(manager().active),
        }

    @app.get("/api/examples")
    async def examples():
        return [{"id": key, "title": title, "question": q} for key, title, q in EXAMPLES]

    @app.post("/api/claims/audit")
    async def audit(body: ReviewPacket):
        return await audit_packet(body)

    @app.post("/api/claims/research")
    async def research_cards(body: ResearchPacket):
        try:
            return await research_packet(body)
        except ValueError:
            raise HTTPException(422, "请检查证据卡，减少一次提交的声明数。") from None

    @app.post("/api/runs", status_code=202)
    async def submit(body: RunRequest):
        try:
            return manager().submit(body)
        except ValidationError as exc:
            errors = exc.errors(include_input=False, include_context=False)
            raise HTTPException(422, "请检查模型连接配置。" + errors[0]["msg"]) from None
        except RuntimeError:
            raise HTTPException(429, "已有 8 个运行中的任务，请稍后再试") from None

    @app.get("/api/runs")
    async def history(limit: int = Query(30, ge=1, le=100)):
        fields = (
            "trace_id",
            "question",
            "created_at",
            "state",
            "mode",
            "outcome",
            "awaiting_approval",
        )
        return [{key: run[key] for key in fields} for run in manager().repository.list_runs(limit)]

    @app.get("/api/runs/{trace_id}")
    async def snapshot(trace_id: str):
        return get_snapshot(trace_id)

    @app.get("/api/runs/{trace_id}/trace")
    async def trace(trace_id: str, after: int = Query(0, ge=0, lt=2**63)):
        get_snapshot(trace_id)
        return manager().repository.events(trace_id, after)

    @app.get("/api/runs/{trace_id}/events")
    async def stream(
        trace_id: str,
        request: Request,
        after: int = Query(0, ge=0, lt=2**63),
        last_event_id: Annotated[str | None, Header()] = None,
    ):
        get_snapshot(trace_id)
        try:
            last_seq = int(last_event_id or 0)
            if not 0 <= last_seq < 2**63:
                raise ValueError
            cursor = max(after, last_seq)
        except ValueError:
            raise HTTPException(400, "Last-Event-ID 须为有效的事件序号") from None

        async def events():
            nonlocal cursor
            quiet = 0
            while not await request.is_disconnected():
                rows = manager().repository.events(trace_id, cursor)
                for event in rows:
                    cursor = event["seq"]
                    data = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
                    yield f"id: {cursor}\ndata: {data}\n\n"
                    if event["kind"] == "done":
                        return
                if not rows and trace_id not in manager().active:
                    return
                quiet = 0 if rows else quiet + 1
                if quiet >= 100:
                    yield ": keep-alive\n\n"
                    quiet = 0
                await asyncio.sleep(0.025 if rows else 0.10)

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/runs/{trace_id}/approve")
    async def approve(trace_id: str, plan: Plan):
        get_snapshot(trace_id)
        try:
            manager().approve(trace_id, plan)
        except ValueError as e:
            raise HTTPException(409, str(e)) from None
        return {"approved": True}

    @app.post("/api/runs/{trace_id}/cancel")
    async def cancel(trace_id: str):
        get_snapshot(trace_id)
        try:
            await manager().cancel(trace_id)
        except ValueError as e:
            raise HTTPException(409, str(e)) from None
        return get_snapshot(trace_id)

    @app.get("/api/corpus")
    async def corpus():
        index = manager().engine.index
        return {"documents": index.documents, "chunks": len(index.chunks)}

    @app.get("/api/search")
    async def search(
        q: str = Query(min_length=1, max_length=600),
        mode: Literal["bm25", "vector", "rrf", "hybrid"] = "hybrid",
        top_k: int = Query(5, ge=1, le=12),
    ):
        return manager().engine.index.search(q, top_k=top_k, mode=mode)

    @app.get("/api/mcp/tools")
    async def mcp():
        registry = build_registry(manager().engine.index, manager().repository)
        return {"tools": registry.list_tools()}

    @app.get("/api/memory")
    async def memory():
        store = manager().repository
        return {"preference": store.get_memory("preference") or "", "recent": store.list_memory(10)}

    @app.put("/api/memory/preference")
    async def preference(body: Preference):
        manager().repository.put_memory("preference", body.value)
        return {"saved": True}

    @app.get("/api/eval/results")
    async def evaluation():
        path = ROOT / "backend/eval/results.json"
        if not path.is_file():
            raise HTTPException(404, "本地评测结果尚未生成")
        return json.loads(path.read_text(encoding="utf-8"))

    return app


app = create_app()
