"""v3 首次运行、验证输入或只读重放。不得覆盖已有批次。"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.eval.real_protocol import MODEL
from backend.eval.v3.archive import OUTPUT, RAW, RESULT, evaluate_archive, verify, write
from backend.eval.v3.data import ROOT, SCHEMA, order_for, public_inputs, validate_set
from backend.eval.v3.trial import run_trial
from scripts.freeze_v3 import lineage
from scripts.gpu_lock import gpu_lease
from scripts.local_llama import server

LOCAL = ROOT / ".local/hop"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


async def collect(client: httpx.AsyncClient, metadata: dict, path: Path, questions, index) -> None:
    async def exchange(role: str, request: dict) -> tuple[dict, float]:
        start = time.perf_counter_ns()
        response = await client.post("/v1/chat/completions", json=request)
        wall = round((time.perf_counter_ns() - start) / 1e6, 3)
        response.raise_for_status()
        return response.json(), wall

    async with client:
        metadata["started_at"] = now()
        for i, q in enumerate(questions):
            order = list(order_for(i))
            row = {
                "id": q.id,
                "question": q.question,
                "order": order,
                "arms": {},
                "completed_at": {},
            }
            for j, arm in enumerate(order, 1):
                trial = await run_trial(arm, q.question, index, exchange)
                row["arms"][arm] = trial
                row["completed_at"][arm] = now()
                # 意外中断保留已经完成的每一组。日志中不输出回答或在线分数。
                write(path / RAW / f"{q.id}.json", row)
                print(
                    f"{i * 4 + j:02}/96 {q.id} {arm} · {trial['requests']} calls · "
                    f"{trial['tokens']} tokens · {trial['wall_ms'] / 1000:.2f}s",
                    flush=True,
                )
        metadata["finished_at"] = now()


def measure(args: argparse.Namespace, path: Path) -> dict:
    meta = {"schema": SCHEMA, "lineage": lineage()}
    questions, index = public_inputs()
    if path.joinpath(RESULT).exists() or path.joinpath(RAW).exists():
        raise FileExistsError("禁止复写或续挑已有批次。重测请显式更换 --output-root。")
    with gpu_lease() as lease:
        meta["lease"] = lease
        if lineage() != meta["lineage"]:
            raise ValueError("排队期间输入或冻结代码发生改变")
        with server(args.server, args.weights, args.device, meta) as http:
            (path / RAW).mkdir(exist_ok=False, parents=True)
            asyncio.run(collect(http, meta, path, questions, index))
    # 必须在退出服务和释放锁之后才做离线复算。元数据单独落盘，复核不需要 GPU。
    write(path / "session.json", meta)
    if lineage() != meta["lineage"]:
        raise ValueError("推理期间修改了材料或冻结代码")
    result = asyncio.run(evaluate_archive(path, meta))
    write(path / RESULT, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", action="store_true")
    group.add_argument("--check", action="store_true")
    group.add_argument("--validate", action="store_true")
    parser.add_argument("--weights", type=Path, default=LOCAL / f"{MODEL}.gguf")
    parser.add_argument(
        "--server",
        type=Path,
        default=LOCAL
        / "llama"
        / ("llama-server.exe" if sys.platform == "win32" else "llama-server"),
    )
    parser.add_argument("--device", default="auto", help="按设备名称选择 NVIDIA Vulkan 独显")
    parser.add_argument("--output-root", type=Path, default=ROOT)
    parser.add_argument(
        "--check-history", action="store_true", help="核对 Git 标签及数据提交，需完整克隆"
    )
    args = parser.parse_args()
    path = args.output_root / OUTPUT
    if args.validate:
        print(validate_set())
        return
    if args.check:
        result = asyncio.run(verify(path))
        if args.check_history and result["lineage"] != lineage():
            raise ValueError("Git 顺序与批次声明不一致")
        print("Replayed all calls and checks. No model requests.")
    else:
        result = measure(args, path)
    print(f"{result['tasks']} trials · {result['requests']} calls · 5000 paired draws")
    for arm, data in result["summary"]["arms"].items():
        values = data["metrics"]
        print(
            f"{arm}: {values['accuracy']['total']}/24 · {values['tokens']['total']} tokens · "
            f"{values['latency_ms']['estimate'] / 1000:.2f} s/trial"
        )


if __name__ == "__main__":
    main()
