"""在同一批题目上运行 3 × 30 个真实离线任务，产出机器可读数据和中文报告。"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean

from backend.core.engine import ResearchEngine
from backend.eval.diagnostics import evidence_order, refinement, retrieval
from backend.eval.metrics import score_case
from backend.eval.report import render_report
from backend.eval.strategies import ARCHITECTURES, execute_strategy
from backend.rag import HybridIndex
from backend.storage import Repository

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATASET = HERE / "dataset.json"


def ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 8) if denominator else None


def summarize(cases: list[dict]) -> dict:
    def total(key: str) -> int:
        return sum(c[key] for c in cases)

    def binary(key: str) -> tuple[int, int]:
        values = [c[key] for c in cases if c[key] is not None]
        return sum(values), len(values)

    passed, size = binary("passed")
    guard_hits, guard_total = binary("guarded")
    recovery_hits, recovery_total = binary("recovered")
    return {
        "completion": ratio(passed, size),
        "recall": ratio(total("fact_hits"), total("fact_total")),
        "citation": ratio(total("citations_valid"), total("citations_total")),
        "guard": ratio(guard_hits, guard_total),
        "recovery": ratio(recovery_hits, recovery_total),
        "latency_ms": round(fmean(c["latency_ms"] for c in cases), 3),
        "tokens": round(fmean(c["tokens"] for c in cases), 1),
        "passed": passed,
        "total": size,
        "fact_hits": total("fact_hits"),
        "fact_total": total("fact_total"),
        "citations_valid": total("citations_valid"),
        "citations_total": total("citations_total"),
        "guard_hits": guard_hits,
        "guard_total": guard_total,
        "recovery_hits": recovery_hits,
        "recovery_total": recovery_total,
    }


def inputs() -> tuple[list[dict], str, str]:
    """输入指纹与记录一起发布，读者能检查知识卡或标签是否改变。"""
    # Windows 检出可能使用 CRLF。指纹统一按 LF，保证跨平台复测对应同一版输入。
    data = DATASET.read_bytes().replace(b"\r\n", b"\n")
    dataset = json.loads(data)
    if len({row["id"] for row in dataset}) != 30 or len(dataset) != 30:
        raise ValueError("基准需要 30 个唯一题号")
    for tier in ("basic", "multi", "adversarial"):
        if sum(row["tier"] == tier for row in dataset) != 10:
            raise ValueError(f"{tier} 分层数量错误")
    corpus = hashlib.sha256()
    for path in sorted((ROOT / "backend/data").glob("*.json")):
        corpus.update(path.name.encode())
        corpus.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return dataset, hashlib.sha256(data).hexdigest(), corpus.hexdigest()


async def evaluate(
    index: HybridIndex, architecture: str, case: dict, *, max_reflections: int = 2
) -> dict:
    # 计时不含一次性建索引、建空表和判分，但包括模型、工具重试与轨迹写入。
    repository = Repository(":memory:")
    try:
        engine = ResearchEngine(repository, index)
        started = time.perf_counter_ns()
        run = await execute_strategy(
            engine,
            architecture,
            case["question"],
            case["failures"],
            max_reflections=max_reflections,
        )
        elapsed = (time.perf_counter_ns() - started) / 1_000_000
        events = repository.events(run.trace_id)
        scoring = score_case(case, run, events, index)
        tool_spans = [
            event["data"]
            for event in events
            if event["kind"] == "span_end" and event["data"]["kind"] == "tool"
        ]
        return {
            **case,
            **scoring,
            "outcome": run.outcome,
            "latency_ms": round(elapsed, 3),
            "tokens": run.usage.prompt_tokens + run.usage.completion_tokens,
            "prompt_tokens": run.usage.prompt_tokens,
            "completion_tokens": run.usage.completion_tokens,
            "report": run.report,
            "sources": [c.chunk_id for c in run.citations],
            "reflections": run.reflections,
            "tool_calls": len(tool_spans),
            "retries": sum(s["retries"] for s in tool_spans),
            "degraded": sum(s["status"] == "degraded" for s in tool_spans),
        }
    finally:
        repository.close()


async def run_benchmark() -> dict:
    dataset, data_hash, corpus_hash = inputs()
    index = HybridIndex()
    names = list(ARCHITECTURES)
    rows: dict[str, list[dict]] = {key: [] for key in names}
    for i, case in enumerate(dataset):
        # 每题轮换三种方案的先后，避免同一架构始终承担首个运行的初始化开销。
        offset = i % len(names)
        for name in names[offset:] + names[:offset]:
            rows[name].append(await evaluate(index, name, case))

    # 主对照仍是三组各 30 题。补查消融仅供归因，不能混入上述分母或延迟。
    disabled = [await evaluate(index, "multi", c, max_reflections=0) for c in dataset]
    return {
        "schema_version": 3,
        "retrieval": retrieval(index, dataset),
        "evidence": {name: evidence_order(rows[name]) for name in ("react", "multi")},
        "refinement": refinement(rows["multi"], disabled),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset_sha256": data_hash,
        "corpus_sha256": corpus_hash,
        "environment": f"Python {platform.python_version()} · {platform.system()} "
        f"{platform.machine()} · SQLite :memory: · offline",
        "architectures": [
            {"id": name, "name": title, "summary": summarize(rows[name]), "cases": rows[name]}
            for name, title in ARCHITECTURES.items()
        ],
    }


def write_results(result: dict, root: Path = ROOT) -> None:
    """先完成全部判分和报告渲染，失败时不以部分数据覆盖上一次成功结果。"""
    bundle = {
        root / "backend/eval/results.json": json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        root / "docs/EVAL_REPORT.md": render_report(result).rstrip() + "\n",
        root / "frontend/public/demo/eval.json": json.dumps(
            result, ensure_ascii=False, separators=(",", ":")
        )
        + "\n",
    }
    for path, content in bundle.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(content, encoding="utf-8", newline="\n")
        temp.replace(path)


def verify_replay(result: dict, root: Path = ROOT) -> None:
    """CI 重跑所有任务，对照公开产物。机器信息、时间戳和耗时不参与一致性判断。"""
    expected = json.loads((root / "backend/eval/results.json").read_bytes())
    for key in ("schema_version", "dataset_sha256", "corpus_sha256"):
        if result[key] != expected[key]:
            raise ValueError(f"{key} 已变化，请复核输入并重新发布基准。")
    for name in ("retrieval", "evidence", "refinement"):
        if result[name] != expected[name]:
            raise ValueError(f"{name} 诊断结果已变化，请检查检索和反思路径。")

    def stable(row: dict) -> dict:
        return {k: v for k, v in row.items() if k != "latency_ms"}

    for before, after in zip(expected["architectures"], result["architectures"], strict=True):
        if before["id"] != after["id"]:
            raise ValueError("基准架构已变更。")
        for old, new in zip(before["cases"], after["cases"], strict=True):
            if stable(old) != stable(new):
                changed = sorted(k for k in stable(new) if new[k] != old.get(k))
                raise ValueError(f"{after['id']} / {new['id']} 复测差异字段 {changed}")
        if stable(before["summary"]) != stable(after["summary"]):
            raise ValueError(f"{after['id']} 汇总指标有变化。")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只读复测并逐题比较，忽略耗时")
    parser.add_argument(
        "--output-root", type=Path, default=ROOT, help="指定独立输出目录，便于比较复测"
    )
    args = parser.parse_args()
    result = asyncio.run(run_benchmark())
    if args.check:
        verify_replay(result, args.output_root)
    else:
        write_results(result, args.output_root)
    for strategy in result["architectures"]:
        s = strategy["summary"]
        print(
            f"{strategy['name']:<26} {s['passed']:>2}/{s['total']} tasks | "
            f"{s['fact_hits']}/{s['fact_total']} facts | "
            f"{s['citations_valid']}/{s['citations_total']} citations | "
            f"{s['latency_ms']:.2f} ms | {s['tokens']:.1f} tokens"
        )
    pair = result["refinement"]
    print(
        f"Refinement off (paired)    {pair['disabled']['passed']:>2}/{pair['total']} tasks | "
        f"{pair['disabled']['tokens']:.1f} tokens"
    )


if __name__ == "__main__":
    main()
