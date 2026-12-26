"""录制离线研究轨迹。使用 --check 可只读核验已发布的静态资源。"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from contextlib import closing
from pathlib import Path

from backend.core.engine import ResearchEngine
from backend.examples import EXAMPLES
from backend.models import Run, RunRequest, State
from backend.rag import HybridIndex
from backend.rag.text import CONCEPTS, STOP_WORDS
from backend.storage import Repository
from backend.tools.catalog import build_registry

DEFAULT = Path(__file__).resolve().parents[1] / "frontend/public/demo"
_PRIVATE = re.compile(
    r'(?i)"(?:[\w-]*api[_-]?key|authorization|password|secret|access_token|base_url)"\s*:'
    r"|\bbearer\s+[\w.+/=-]+|\bsk-[\w-]{10,}|[a-z]:\\\\|file://|/(?:Users|home)/[^/]+/"
)


def _encode(data: dict) -> str:
    # 不依赖脱敏占位符。若未来模型配置或机器路径被加入公开结构，发布前应直接失败。
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if _PRIVATE.search(raw):
        raise ValueError("静态样例含有凭据字段或本机路径")
    return raw + "\n"


def _catalog(index: HybridIndex) -> dict[str, dict]:
    with closing(Repository(":memory:")) as repo:
        tools = build_registry(index, repo).list_tools()
    examples = [{"id": key, "title": title, "question": q} for key, title, q in EXAMPLES]
    return {
        "manifest": {
            "examples": examples,
            "documents": len(index.documents),
            "chunks": len(index.chunks),
        },
        "corpus": {
            "documents": [doc.model_dump(mode="json") for doc in index.documents],
            "chunks": len(index.chunks),
            "stop_words": sorted(STOP_WORDS),
            "concepts": [list(group) for group in CONCEPTS],
        },
        "tools": {"tools": tools},
    }


def _validate(records: dict[str, dict], index: HybridIndex) -> None:
    kinds: set[str] = set()
    chunks = {c.chunk_id: c for c in index.chunks}
    for key, _, question in EXAMPLES:
        run = Run.model_validate(records[key]["run"])
        events = records[key]["events"]
        if (
            run.state != State.COMPLETED
            or run.mode != "offline"
            or run.usage.context_budget != 760
            or run.question != question
            or not run.report
            or not run.citations
            or not run.plan
        ):
            raise ValueError(f"{key} 的任务未完成或题目已变更")
        if (
            not events
            or events[-1]["kind"] != "done"
            or events[-1]["data"]["state"] != run.state
            or any(
                e["seq"] != seq or e["trace_id"] != run.trace_id for seq, e in enumerate(events, 1)
            )
        ):
            raise ValueError(f"{key} 的轨迹缺失或序号不连续")
        text = "".join(e["data"]["text"] for e in events if e["kind"] == "report_delta")
        if text != run.report:
            raise ValueError(f"{key} 的流式正文与最终报告不一致")
        sources = [e["data"]["citations"] for e in events if e["kind"] == "sources"]
        if sources != [records[key]["run"]["citations"]]:
            raise ValueError(f"{key} 的引用与轨迹记录不一致")
        for citation in run.citations:
            hit = chunks.get(citation.chunk_id)
            if not hit or (hit.text, hit.url) != (citation.text, citation.url):
                raise ValueError(f"{key} 的引用已失效")
        kinds.update(e["kind"] for e in events)
    if not {"refine", "compression"} <= kinds:
        raise ValueError("五个样例应至少展示一次补查和一次上下文压缩")


def _write_bundle(output: Path, bundle: dict[str, str]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    for key, raw in bundle.items():
        temp = output / f"{key}.json.tmp"
        temp.write_text(raw, encoding="utf-8", newline="\n")
        temp.replace(output / f"{key}.json")


async def export_demo(output: Path = DEFAULT, *, check: bool = False) -> None:
    index = HybridIndex()
    catalog = _catalog(index)
    records = {}
    if check:
        for key in [*catalog, *(k for k, _, _ in EXAMPLES)]:
            path = output / f"{key}.json"
            records[key] = json.loads(await asyncio.to_thread(path.read_bytes))
        if any(records[key] != data for key, data in catalog.items()):
            raise ValueError("示例清单、语料或工具描述已过期，请重新录制")
    else:
        records.update(catalog)
        for key, _, question in EXAMPLES:
            # 每题使用全新的内存库，不读用户历史、偏好或模型环境变量。
            with closing(Repository(":memory:")) as repo:
                request = RunRequest(
                    question=question, mode="offline", web=False, context_budget=760
                )
                run = await ResearchEngine(repo, index).run(request, raise_errors=True)
                records[key] = {
                    "run": run.model_dump(mode="json"),
                    "events": repo.events(run.trace_id),
                }

    _validate(records, index)
    # 所有样例验收后再写盘。只更新录制器负责的文件，评测数据归基准脚本管理。
    bundle = {key: _encode(data) for key, data in records.items()}
    if not check:
        await asyncio.to_thread(_write_bundle, output, bundle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT, help="静态 JSON 的输出目录")
    parser.add_argument("--check", action="store_true", help="只读检查已有文件")
    args = parser.parse_args()
    asyncio.run(export_demo(args.output, check=args.check))
    print(f"Validated {len(EXAMPLES)} offline research traces.")
