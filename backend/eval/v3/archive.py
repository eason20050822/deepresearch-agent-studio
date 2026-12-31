"""完整性审核。对每次调用逐一重放原请求，独立复算判分和配对统计。"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from backend.eval.real_eval import digest
from backend.eval.real_protocol import MODEL, WEIGHTS_SHA256
from backend.eval.v3.controls import diagnostic
from backend.eval.v3.data import (
    ARMS,
    DATA,
    ROOT,
    SCHEMA,
    TAG,
    gold_keys,
    order_for,
    public_inputs,
    validate_set,
)
from backend.eval.v3.score import score
from backend.eval.v3.stats import summarize
from backend.eval.v3.trial import run_trial
from backend.rag import HybridIndex
from scripts.freeze_v3 import input_hashes, verify_code
from scripts.gpu_lock import POLL_SECONDS
from scripts.local_llama import HOST, SETTINGS

OUTPUT = DATA.relative_to(ROOT)
RESULT = "results.json"
RAW = "raw"


def write(path: Path, data: dict) -> None:
    content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(content, encoding="utf-8", newline="\n")
    temp.replace(path)


def load_case(path: Path, uid: str) -> dict:
    return json.loads((path / RAW / f"{uid}.json").read_bytes())


def grade(raw: dict, key, index: HybridIndex) -> dict:
    def summary(trial: dict) -> dict:
        return {
            **{
                k: v
                for k, v in trial.items()
                if k not in {"calls", "graph", "shadow", "report", "reviews"}
            },
            "score": score(raw["question"], key, trial, index),
        }

    def check_draft(repeat: bool) -> dict:
        replay = diagnostic(raw["arms"]["D"], raw["question"], index, repeat=repeat)
        return {**summary(replay), "report": replay["report"]}

    return {
        "id": raw["id"],
        "family": key.family,
        "order": raw["order"],
        "raw_sha256": digest(raw),
        "arms": {arm: summary(raw["arms"][arm]) for arm in ARMS},
        "shadow": check_draft(False),
        "repeat": check_draft(True),
    }


async def replay_trial(question: str, arm: str, before: dict, index: HybridIndex) -> None:
    pending = list(before["calls"])

    async def recorded(role: str, request: dict) -> tuple[dict, float]:
        for i, call in enumerate(pending):
            if (call["role"], call["request"]) == (role, request):
                pending.pop(i)
                return call["response"], call["wall_ms"]
        raise ValueError(f"{arm} / {role} 找不到完全一致的原始输入")

    checked = await run_trial(arm, question, index, recorded)
    if pending or Counter(map(digest, before["calls"])) != Counter(map(digest, checked["calls"])):
        raise ValueError("请求、回包、策略拦截或重试记录不一致")
    wall = before["wall_ms"]
    if not math.isfinite(wall) or wall < max(c["wall_ms"] for c in before["calls"]):
        raise ValueError("任务时间小于单次请求")
    if {**checked, "wall_ms": wall, "calls": before["calls"]} != before:
        raise ValueError(f"{arm} 状态、证据、图谱、报告或用量不一致")


def _check_metadata(record: dict) -> None:
    if record["schema"] != SCHEMA or record["lineage"]["tag"] != TAG:
        raise ValueError("协议版本错误")
    if (
        record["lineage"]["manifest"] != verify_code()
        or input_hashes() != record["lineage"]["inputs"]
    ):
        raise ValueError("冻结文件或盲测输入变化")
    if record["model"] != {"alias": MODEL, "sha256": WEIGHTS_SHA256, "bytes": 4683073536}:
        raise ValueError("模型身份不符")
    server = record["server"]
    device = server["device"].split(":", 1)[0]
    code = "none" if device == "CPU" else device
    layers = "0" if code == "none" else "99"
    if (
        server["host"] != HOST
        or not server["stopped"]
        or server["exit_code"] != 0
        or not re.fullmatch(r"[0-9a-f]{64}", server["sha256"])
        or server["options"] != [*SETTINGS, "--device", code, "--gpu-layers", layers]
        or not server["shutdown"]
        or record["lease"]["poll_seconds"] != POLL_SECONDS
    ):
        raise ValueError("服务参数或清理状态异常")
    times = [
        datetime.fromisoformat(t)
        for t in [
            record["lease"]["acquired"],
            record["started_at"],
            record["finished_at"],
            record["lease"]["released"],
        ]
    ]
    if any(t.tzinfo is None for t in times) or times != sorted(times):
        raise ValueError("运行时间不在 GPU 锁持有期内")


def check_response(response: dict, version: str, start: datetime, end: datetime) -> None:
    """服务时钟为整数秒。核对每个回包的时间窗与两套计数，不依赖评分结果。"""
    fingerprint = response["system_fingerprint"].split("-")[-1]
    timings = response["timings"]
    usage = response["usage"]
    if (
        response["object"] != "chat.completion"
        or not fingerprint
        or fingerprint not in version
        or not start.timestamp() - 2 <= response["created"] <= end.timestamp() + 2
        or timings["prompt_n"] + timings["cache_n"] != usage["prompt_tokens"]
        or timings["predicted_n"] != usage["completion_tokens"]
        or timings["cache_n"] != usage["prompt_tokens_details"]["cached_tokens"]
    ):
        raise ValueError("模型服务指纹、生成时间或独立计数不一致")


async def evaluate_archive(path: Path, metadata: dict) -> dict:
    """此处才读取答案文件。每次提交校验都重新运行 96 条路径，不启动服务。"""
    _check_metadata(metadata)
    info = validate_set()
    questions, index = public_inputs()
    keys = gold_keys()
    expected = {q.id + ".json" for q in questions}
    if {x.name for x in (path / RAW).glob("*.json")} != expected:
        raise ValueError("存在缺失或额外的原始档案")
    ids = set()
    rows = []
    runtime = 0.0
    stamp = datetime.fromisoformat(metadata["started_at"])
    end = datetime.fromisoformat(metadata["finished_at"])
    for i, q in enumerate(questions):
        raw = load_case(path, q.id)
        order = order_for(i)
        if (
            raw["id"] != q.id
            or raw["question"] != q.question
            or tuple(raw["order"]) != order
            or list(raw["arms"]) != list(order)
        ):
            raise ValueError(f"{q.id} 题目或预注册顺序不一致")
        for arm in order:
            trial = raw["arms"][arm]
            finished = datetime.fromisoformat(raw["completed_at"][arm])
            if finished < stamp or finished > end:
                raise ValueError("完成时间与执行顺序不一致")
            runtime += trial["wall_ms"]
            for call in trial["calls"]:
                response = call["response"]
                uid = response["id"]
                if not uid or uid in ids:
                    raise ValueError("响应 ID 为空或重复")
                check_response(response, metadata["server"]["version"], stamp, finished)
                ids.add(uid)
            stamp = finished
            await replay_trial(q.question, arm, trial, index)
        rows.append(grade(raw, keys[q.id], index))
    seconds = (end - datetime.fromisoformat(metadata["started_at"])).total_seconds()
    if runtime > seconds * 1000 + 1000:
        raise ValueError("顺序执行的总墙钟无法覆盖各组时间")
    return {
        **metadata,
        "validated": info,
        "tasks": len(questions) * len(ARMS),
        "requests": len(ids),
        "records_sha256": digest(rows),
        "cases": rows,
        "summary": summarize(rows),
    }


async def verify(path: Path) -> dict:
    record = json.loads((path / RESULT).read_bytes())
    fields = {"schema", "lineage", "server", "model", "lease", "started_at", "finished_at"}
    metadata = {k: record[k] for k in sorted(fields)}
    if json.loads((path / "session.json").read_bytes()) != metadata:
        raise ValueError("服务关闭时的批次快照与档案不一致")
    result = await evaluate_archive(path, metadata)
    if record != result:
        raise ValueError("结果、评分或 5,000 次配对抽样未通过复核")
    return result
