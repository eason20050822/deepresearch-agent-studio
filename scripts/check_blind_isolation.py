"""用冻结提交在另一进程回放首批真实请求。临时工作区没有新题答案、回包或分数。

这个事后检查只验证公开输入和逐次响应足以重建执行结果。它不是安全沙箱或硬件证明。
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
TAG = "v3-falsifier-freeze"
FREEZE = "0d422ab9b4fb07195d4f95c3f91f799cd27bda70"
SEAL = "03eeec2b9731ffb2287212789f3742883788163e"
ARCHIVE = "8a6c5464fd63c9f833fab36f0a73c408a8e68fba"
DATA = "backend/eval/blind_v3"
PUBLIC = ("corpus.json", "questions.json")


def encode(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def trial_digest(trial: dict) -> str:
    """保留每次原始调用、验证、工具、图和报告。并发返回顺序和回放总时长不可复刻。"""
    body = {k: v for k, v in trial.items() if k not in ("calls", "wall_ms")}
    body["calls"] = sorted(hashlib.sha256(encode(c)).hexdigest() for c in trial["calls"])
    return hashlib.sha256(encode(body)).hexdigest()


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def prepare(folder: Path) -> list[dict]:
    """用固定 Git 对象，避免从当前未提交文件、生成的前端或结果表读取策略。"""
    if git("rev-parse", f"{TAG}^{{commit}}").decode().strip() != FREEZE:
        raise ValueError("冻结标签已变更")
    for a, b in ((FREEZE, SEAL), (SEAL, ARCHIVE), (ARCHIVE, "HEAD")):
        git("merge-base", "--is-ancestor", a, b)
    if git("ls-tree", "-r", "--name-only", FREEZE, "--", DATA):
        raise ValueError("冻结提交已有盲测资料")
    manifest = json.loads(git("show", FREEZE + ":backend/eval/v3_freeze.json"))
    names = {k: v for k, v in manifest["files"].items() if k.startswith("backend/")}
    with ZipFile(io.BytesIO(git("archive", "--format=zip", FREEZE, "--", *names))) as z:
        for name, expected in names.items():
            body = z.read(name)
            target = folder / name
            if (
                not target.resolve().is_relative_to(folder)
                or hashlib.sha256(body.replace(b"\r\n", b"\n")).hexdigest() != expected
            ):
                raise ValueError("冻结文件路径或指纹有误")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
    # 旧 benchmark 在顶层导入排版器。它不在推理清单中，也从冻结提交取当时的版本。
    renderer = "backend/eval/report.py"
    (folder / renderer).write_bytes(git("show", f"{FREEZE}:{renderer}"))
    public = folder / DATA
    public.mkdir()
    for file in PUBLIC:
        (public / file).write_bytes(git("show", f"{SEAL}:{DATA}/{file}"))
    with ZipFile(io.BytesIO(git("archive", "--format=zip", ARCHIVE, "--", DATA + "/raw"))) as z:
        # 只有父进程读取原始任务。禁止把 zip 展开到子进程路径。
        return [json.loads(z.read(n)) for n in sorted(z.namelist()) if not n.endswith("/")]


def next_reply(pending: list[dict], role: str, request: dict) -> list:
    """按角色与完整请求匹配。重复调用独立消费，不依赖线程的返回次序。"""
    key = encode(request)
    for i, call in enumerate(pending):
        if call["role"] == role and encode(call["request"]) == key:
            pending.pop(i)
            return [call["response"], call["wall_ms"]]
    raise ValueError(f"{role} 的请求与归档不符，停止提供回包")


def trials(records: list[dict]) -> Iterator[tuple[str, str, dict]]:
    for row in records:
        if sorted(row["order"]) != list("ABCD"):
            raise ValueError("每题必须有四次独立运行")
        for arm in row["order"]:
            yield row["id"], arm, row["arms"][arm]


async def serve(child: asyncio.subprocess.Process, records: list[dict]) -> tuple[int, int]:
    assert child.stdout and child.stdin
    count = requests = 0
    for uid, arm, trial in trials(records):
        pending = list(trial["calls"])
        while line := await child.stdout.readline():
            msg, key, group, *content = json.loads(line)
            if (key, group) != (uid, arm):
                raise ValueError("题目或执行次序不同")
            if msg == "done":
                if pending or content != [trial_digest(trial)]:
                    raise ValueError(f"{uid}/{arm} 有剩余请求或回放结果不一致")
                count += 1
                break
            if msg != "request" or len(content) != 2:
                raise ValueError("无法识别的回放消息")
            reply = next_reply(pending, *content)
            child.stdin.write(encode(reply) + b"\n")
            await child.stdin.drain()
            requests += 1
        else:
            raise ValueError(f"子进程在 {uid}/{arm} 提前退出")
    child.stdin.close()
    if await child.stdout.read() or await child.wait() != 0:
        raise ValueError("子进程未正常结束或产生了额外请求")
    return count, requests


async def check(folder: Path, records: list[dict]) -> None:
    # -I 隔离导入路径，-B 禁止写入字节码。不继承 Python 路径、模型配置或密钥。
    keep = ("systemroot", "windir", "temp", "tmp", "lang", "lc_all", "systemdrive", "path")
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(SCRIPT),
        "--worker",
        cwd=folder,
        env={k: v for k, v in os.environ.items() if k.lower() in keep},
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=1 << 20,
    )
    try:
        count, calls = await asyncio.wait_for(serve(child, records), timeout=180)
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()
    if (count, calls) != (96, 762):
        raise ValueError("首批档案数量不符")
    print(
        f"Verified {count} trials and {calls} exact requests from {TAG} without v3 gold or scores."
    )


def emit(*message) -> None:
    sys.stdout.buffer.write(encode(message) + b"\n")
    sys.stdout.buffer.flush()


async def worker() -> None:
    folder = Path.cwd()
    files = {folder / DATA / name for name in PUBLIC}
    if not sys.flags.isolated or set((folder / DATA).iterdir()) != files:
        raise ValueError("工作目录仅应包含新题面和语料两份盲测文件")

    def guard(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen"}:
            raise RuntimeError("回放不允许网络或额外进程")
        if event == "open" and isinstance(args[0], (str, bytes)):
            path = Path(os.fsdecode(args[0]))
            if "blind_v3" in path.parts and path.resolve() not in files:
                raise RuntimeError("回放期间不应访问其他盲测文件")

    sys.addaudithook(guard)
    sys.path.insert(0, str(folder))
    from backend.eval.v3.data import order_for, public_inputs
    from backend.eval.v3.trial import run_trial

    questions, index = public_inputs()
    for i, q in enumerate(questions):
        for arm in order_for(i):

            async def exchange(role, request, uid=q.id, group=arm):
                emit("request", uid, group, role, request)
                response, wall = json.loads(sys.stdin.buffer.readline())
                return response, wall

            result = await run_trial(arm, q.question, index, exchange)
            emit("done", q.id, arm, trial_digest(result))


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        asyncio.run(worker())
    elif sys.argv[1:] == ["--check"]:
        with TemporaryDirectory(prefix="studio-frozen-") as directory:
            dest = Path(directory).resolve()
            asyncio.run(check(dest, prepare(dest)))
    else:
        raise SystemExit("python -m scripts.check_blind_isolation --check")
