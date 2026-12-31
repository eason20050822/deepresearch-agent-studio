"""只管理本次启动的 llama-server 子进程。临时凭据和本机路径不进入评测档案。"""

from __future__ import annotations

import hashlib
import os
import platform
import secrets
import signal
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from backend.eval.real_protocol import MODEL, WEIGHTS_SHA256

HOST = "127.0.0.1"
SETTINGS = [
    "--offline",
    "--no-ui",
    "--no-slots",
    "--no-agent",
    "--parallel",
    "1",
    "--ctx-size",
    "8192",
    "--seed",
    "0",
    "--flash-attn",
    "on",
    "--cache-ram",
    "0",
    "--no-cache-prompt",
    "--threads",
    "4",
]


def choose_device(devices: list[str], requested: str) -> tuple[str, str]:
    """系统可能重排 Vulkan 编号。auto 只在找到独显时使用，避免误把核显耗时当独显。"""
    entries = {
        line.strip().split(":", 1)[0]: line.strip().split(" (")[0]
        for line in devices
        if ":" in line
    }
    if requested == "none":
        return "none", "CPU"
    if requested == "auto":
        for name, label in entries.items():
            if name.startswith("Vulkan") and "NVIDIA" in label:
                return name, label
        raise ValueError("未发现 NVIDIA Vulkan 设备，请显式指定 --device")
    if requested not in entries:
        raise ValueError("未找到请求的计算设备")
    return requested, entries[requested]


def sha256(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def _stop(process: subprocess.Popen) -> str:
    if process.poll() is not None:
        return "already_exited"
    try:
        event = signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT
        process.send_signal(event)
        process.wait(timeout=20)
        return event.name
    except (OSError, subprocess.TimeoutExpired):
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
            return "terminate"
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
            return "kill"


def _ready(client: httpx.Client, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("llama-server 启动失败，请检查设备和显存")
        try:
            if client.get("/health").is_success:
                models = client.get("/v1/models")
                models.raise_for_status()
                if MODEL not in {m["id"] for m in models.json()["data"]}:
                    raise ValueError("回环端点模型别名不符")
                return
        except httpx.TransportError:
            pass
        time.sleep(0.25)
    raise TimeoutError("llama-server 未在 150 秒内就绪")


@contextmanager
def server(binary: Path, weights: Path, device: str, record: dict) -> Iterator[httpx.AsyncClient]:
    binary, weights = binary.resolve(strict=True), weights.resolve(strict=True)
    actual = sha256(weights)
    if actual != WEIGHTS_SHA256:
        raise ValueError("GGUF 的 SHA-256 与协议不符，未启动推理")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("LLAMA_", "OPENAI_", "HF_", "GGML_", "LLM_"))
    }
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    startup = None
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE

    def info(flag: str) -> str:
        result = subprocess.run(
            [str(binary), flag],
            env=env,
            startupinfo=startup,
            check=True,
            timeout=30,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return (result.stdout + result.stderr).strip()

    devices = info("--list-devices").splitlines()
    device, label = choose_device(devices, device)
    options = [*SETTINGS, "--device", device, "--gpu-layers", "0" if device == "none" else "99"]
    record["model"] = {"alias": MODEL, "sha256": actual, "bytes": weights.stat().st_size}
    metadata = record["server"] = {
        "version": info("--version"),
        "sha256": sha256(binary),
        "platform": platform.system(),
        "device": label or "CPU",
        "options": options,
        "host": HOST,
        "stopped": False,
    }
    with tempfile.TemporaryDirectory(prefix="studio-llama-") as tmp:
        key = secrets.token_urlsafe(32)
        keyfile = Path(tmp) / "key"
        keyfile.write_text(key + "\n", "ascii")
        headers = {"Authorization": f"Bearer {key}"}
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
        url = f"http://{HOST}:{port}"
        cmd = [
            str(binary),
            "-m",
            weights.name,
            "--alias",
            MODEL,
            "--host",
            HOST,
            "--port",
            str(port),
            "--api-key-file",
            str(keyfile),
            *options,
        ]
        process = subprocess.Popen(
            cmd,
            cwd=weights.parent,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            startupinfo=startup,
        )
        try:
            with httpx.Client(base_url=url, headers=headers, timeout=3, trust_env=False) as probe:
                _ready(probe, process)
            print(f"Ready: {label or 'CPU'}, pid={process.pid}, {HOST}:{port}", flush=True)
            yield httpx.AsyncClient(
                base_url=url,
                headers=headers,
                trust_env=False,
                follow_redirects=False,
                timeout=300,
            )
        finally:
            metadata["shutdown"] = _stop(process)
            metadata["exit_code"] = process.returncode
            with socket.socket() as sock:
                sock.settimeout(1)
                metadata["stopped"] = (
                    process.poll() is not None and sock.connect_ex((HOST, port)) != 0
                )
            print(f"Server stopped={metadata['stopped']} via {metadata['shutdown']}", flush=True)
            if not metadata["stopped"]:
                raise RuntimeError("模型子进程或回环端口尚未释放")
