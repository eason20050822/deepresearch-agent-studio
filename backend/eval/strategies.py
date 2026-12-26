"""三条实验路径。策略只接触问题和故障注入次数，不能访问判分词与黄金段落。"""

from __future__ import annotations

import re

from backend.core.engine import ResearchEngine
from backend.core.session import Session
from backend.models import Citation, Run, RunRequest, State, Subtask

ARCHITECTURES = {
    "direct": "Baseline-Direct",
    "react": "Single-ReAct",
    "multi": "DeepResearch-MultiAgent",
}


def _closed_book(question: str) -> dict:
    """用有限的通用概念模拟闭卷常识，既不查询索引，也不把任何评测答案拼入提示词。

    它不是一个预训练模型。所测的是这三套固定程序的差别，不能推断某种商用
    模型的闭卷水平。脱离常识范围时允许拒答，绝不凭空编一个具体数字。
    """
    priors = [
        (
            r"\bMCP\b|工具发现",
            "MCP 通过 tools/list 枚举工具，用 inputSchema 描述参数，tools/call 发起调用。",
        ),
        (
            r"ReAct|规划|Plan-and-Execute",
            "规划器先生成多步计划，执行器按步骤调用工具。ReAct 每步由观察决定动作。",
        ),
        (r"工作流|路由", "路由通过输入分类选择专门的提示词或工具，固定工作流适合路径已知的请求。"),
        (r"审批|HITL", "高影响操作执行前应给人展示参数并征求确认，流程在获得授权后才继续。"),
        (
            r"智能体|Agent",
            "智能体把任务拆解与工具使用结合起来，多个角色协作时还要检查信息传递和最终验收。",
        ),
        (
            r"\bRRF\b|排名融合",
            "RRF 将各路的 1/(k+rank) 相加，rank 从一开始，未入榜的通道贡献为零。",
        ),
        (
            r"BM25|向量检索",
            "BM25 侧重字面匹配，向量检索按相似度召回。异量纲分数需要归一化或按名次融合。",
        ),
        (
            r"GraphRAG",
            "GraphRAG 可以在实体图上形成社区，对各社区摘要生成局部回答，再汇总成全局结果。",
        ),
        (
            r"RAG|检索|引用",
            "检索增强生成需要分别检查检索质量、回答正确性以及每条引用能否支撑对应陈述。",
        ),
        (
            r"缓存|KV Cache",
            "自回归解码复用历史的键和值。量化和压缩会改变内存成本，也可能影响模型精度。",
        ),
        (
            r"TPU|GPU|HBM|芯片|推理",
            "显存容量限制模型和批量的大小，内存带宽影响读取速度，峰值算力不能代表服务延迟。",
        ),
        (
            r"汽车|电车|特斯拉|比亚迪|电池|充电",
            "比较新能源汽车数据时要统一时期和地区，区分纯电、插混、商用车以及生产和交付口径。",
        ),
        (
            r"量子|码距|Willow|Qubit|光镊",
            "逻辑量子比特依赖物理比特和解码器，讨论错误率要同时说明编码、测量条件和统计周期。",
        ),
    ]
    notes = [text for pattern, text in priors if re.search(pattern, question, re.I)]
    if not notes:
        return {"report": "证据不足，无法确认所问事实。", "outcome": "abstained"}
    return {"report": "\n\n".join(notes[:3]), "outcome": "answered"}


async def _direct(session: Session) -> None:
    run = session.run
    answer = await session.ask(
        "Direct",
        {"question": run.question},
        lambda: _closed_book(run.question),
        "仅凭已有知识作答。没有可靠信息时说明无法确认，不添加虚构引用。",
    )
    run.report = answer["report"]
    run.outcome = answer["outcome"]


async def _single(engine: ResearchEngine, session: Session) -> None:
    """同一个 Researcher 以原问题执行 ReAct，共享工具保护，不经过 Planner 和 Critic。"""
    run = session.run
    task = Subtask(id="single", question=run.question)
    claims = await engine.researcher.research(session, task, single=True)
    run.citations = [
        Citation(number=i, **session.evidence[c.chunk_id].model_dump())
        for i, c in enumerate(claims, 1)
    ]
    # 将末次抽取式输出记入同一角色，不使用 Writer 的分析与核查逻辑。
    body = "\n\n".join(f"{c.text}[{c.number}]" for c in run.citations)
    answer = await session.ask(
        "Researcher",
        {"question": run.question, "observations": [c.text for c in run.citations]},
        lambda: {"report": body or "证据不足，无法确认所问事实。"},
        "从刚才选择的观察中作答，按顺序附上对应编号。",
    )
    run.report = answer["report"]
    run.outcome = "answered" if claims else "abstained"


async def execute_strategy(
    engine: ResearchEngine, strategy: str, question: str, failures: int, *, max_reflections: int = 2
) -> Run:
    if strategy not in ARCHITECTURES:
        raise ValueError("未知实验架构")
    request = RunRequest(
        question=question, mode="offline", web=False, max_reflections=max_reflections
    )
    session = engine.prepare(request, failures=failures)
    if strategy == "multi":
        return await engine.execute(session, raise_errors=True)

    run = session.run
    with session.trace.span(
        ARCHITECTURES[strategy], "Runtime", {"question": question}, "run"
    ) as span:
        if strategy == "direct":
            await _direct(session)
        else:
            await _single(engine, session)
        span.finish(output={"report": run.report, "outcome": run.outcome})
    # 对照组不走多角色状态图，不伪造规划/审核等实际没有发生的事件。
    run.state = State.COMPLETED
    session.save()
    session.trace.emit("done", state=run.state.value, outcome=run.outcome)
    return run
