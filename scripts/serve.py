"""在同一终端管理本机 FastAPI 和 Vite。只停止本次启动的进程，不接管已有服务。"""

from __future__ import annotations

import argparse
import asyncio
import os
import socket
import subprocess
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from backend.examples import EXAMPLES
from backend.main import create_app

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
HOST = "127.0.0.1"
API = f"http://{HOST}:8000/api"
WEB = f"http://{HOST}:5173"
STUDIO = WEB + "/?local=1#/studio"


def check_ports() -> None:
    for port in (8000, 5173):
        try:
            with socket.socket() as sock:
                sock.bind((HOST, port))
        except OSError as error:
            raise RuntimeError(f"本机端口 {port} 不可用。请先关闭占用它的服务。") from error


async def ready(client: httpx.AsyncClient, vite: subprocess.Popen, server: uvicorn.Server) -> None:
    """两个服务都真正可用后才打开浏览器，避免首次编译时出现连接失败页面。"""
    for _ in range(150):
        if vite.poll() is not None or server.should_exit:
            raise RuntimeError("服务提前退出，请检查端口和依赖。")
        if server.started:
            try:
                health = await client.get(API + "/health", timeout=1)
                page = await client.get(WEB, timeout=1)
                if health.json().get("ok") and "DeepResearch Studio" in page.text:
                    return
            except httpx.TransportError:
                pass
        await asyncio.sleep(0.2)
    raise RuntimeError("本机服务启动超时。")


async def smoke_test(client: httpx.AsyncClient) -> None:
    """使用内存库跑完整的离线任务，检查真实 HTTP 流与最终快照，不影响用户数据。"""
    request = {"mode": "offline", "question": EXAMPLES[0][2], "web": False}
    response = await client.post(API + "/runs", json=request)
    response.raise_for_status()
    path = API + "/runs/" + response.json()["trace_id"]
    stream = await client.get(path + "/events")
    run = (await client.get(path)).json()
    if (
        '"kind":"done"' not in stream.text
        or run["state"] != "COMPLETED"
        or not run["citations"]
        or "[1]" not in run["report"]
    ):
        raise RuntimeError("离线任务、SSE 或引用检查失败。")
    print(f"Smoke test OK | COMPLETED | SSE done | {len(run['citations'])} citations")


async def serve(vite: subprocess.Popen, args: argparse.Namespace) -> None:
    app = create_app(":memory:" if args.smoke_test else None)
    server = uvicorn.Server(
        uvicorn.Config(app, host=HOST, port=8000, access_log=False, timeout_graceful_shutdown=3)
    )
    backend = asyncio.create_task(server.serve())
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=20) as client:
            await ready(client, vite, server)
            if args.smoke_test:
                await smoke_test(client)
                return
        print(
            f"\n研究工作台  {STUDIO}\n接口文档    {API[:-4]}/docs\n按 Ctrl+C 停止两端服务。\n",
            flush=True,
        )
        if not args.no_browser:
            await asyncio.to_thread(webbrowser.open, STUDIO)
        while not backend.done():
            if vite.poll() is not None:
                raise RuntimeError("Vite 已退出。")
            await asyncio.sleep(0.3)
    finally:
        server.should_exit = True
        await backend


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    check_ports()
    # 直接启动 Node，不留下 npm、cmd 等中间进程。密钥只供 Python 后端使用。
    env = {k: v for k, v in os.environ.items() if k not in {"OPENAI_API_KEY", "TAVILY_API_KEY"}}
    vite = subprocess.Popen(
        ["node", "node_modules/vite/bin/vite.js", "--host", HOST, "--port", "5173", "--strictPort"],
        cwd=FRONTEND,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env=env,
    )
    try:
        asyncio.run(serve(vite, args))
    finally:
        if vite.poll() is None:
            vite.terminate()
            try:
                vite.wait(timeout=4)
            except subprocess.TimeoutExpired:
                vite.kill()
                vite.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, httpx.HTTPError) as error:
        raise SystemExit(f"启动失败，{error}") from None
