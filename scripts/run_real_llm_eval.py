"""--run 启动专用回环服务做 12 道真实配对推理。--check 无网络、无模型，只复核公开存档。"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.eval.real_eval import (
    CONTROL_RESULT,
    RESULT,
    arm_order,
    digest,
    load_sample,
    run_arm,
    summarize,
    verify_archive,
)
from backend.eval.real_protocol import MODEL
from scripts.local_llama import server

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local/hop"


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


async def measure(http: httpx.AsyncClient, record: dict) -> None:
    async def post(role: str, request: dict) -> tuple[dict, float]:
        start = time.perf_counter_ns()
        response = await http.post("/v1/chat/completions", json=request)
        elapsed = round((time.perf_counter_ns() - start) / 1e6, 3)
        response.raise_for_status()
        return response.json(), elapsed

    async with http:
        sample, record["inputs"] = load_sample()
        record["started_at"] = _timestamp()
        for i, (case, index) in enumerate(sample):
            order = arm_order(i, record["schema_version"] == 2)
            row = {"id": case["id"], "question": case["question"], "order": list(order)}
            for arm in row["order"]:
                result = await run_arm(case, index, arm, post)
                row[arm] = result
                print(
                    f"{case['id']} {arm:<7} passed={result['score']['passed']}"
                    f" requests={result['requests']} tokens={result['tokens']}"
                    f" wall={result['wall_ms']:.1f}ms blocks={result['blocks']}",
                    flush=True,
                )
            record["cases"].append(row)
    record["finished_at"] = _timestamp()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--run", action="store_true")
    parser.add_argument("--weights", type=Path, default=LOCAL / f"{MODEL}.gguf")
    parser.add_argument(
        "--server",
        type=Path,
        default=LOCAL / "llama" / ("llama-server.exe" if os.name == "nt" else "llama-server"),
    )
    parser.add_argument("--device", default="Vulkan0", help="llama.cpp 设备名；CPU 用 none")
    parser.add_argument("--output-root", type=Path, default=ROOT)
    parser.add_argument("--refine-control", action="store_true", help="另跑三组同题补查控制实验")
    args = parser.parse_args()
    path = args.output_root / (CONTROL_RESULT if args.refine_control else RESULT)
    version = 2 if args.refine_control else 1
    if args.check:
        record = json.loads(path.read_bytes())
        if record["schema_version"] != version:
            raise ValueError("档案与所选实验不符")
        asyncio.run(verify_archive(record))
        print("Verified stored requests, raw responses, usage, evidence and grades. No inference.")
    else:
        if path.exists():
            parser.error("目标已有实测档案。使用 --output-root 指定新目录，保留首轮数据。")
        record = {"schema_version": version, "cases": []}
        with server(args.server, args.weights, args.device, record) as http:
            asyncio.run(measure(http, record))
        record["records_sha256"] = digest(record["cases"])
        record["summary"] = summarize(record["cases"], args.refine_control)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(
            json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        asyncio.run(verify_archive(record))
        temp.replace(path)
    print(json.dumps(record["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
