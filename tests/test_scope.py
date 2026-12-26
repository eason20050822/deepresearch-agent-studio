"""题库之外的限定条件、冲突及派生数字回归。"""

import pytest

from backend.core.critic import check_evidence
from backend.core.engine import ResearchEngine
from backend.eval.metrics import score_case
from backend.examples import EXAMPLES
from backend.models import Claim, RunRequest
from backend.rag import HybridIndex
from backend.storage import Repository


@pytest.fixture(scope="module")
def index():
    return HybridIndex()


@pytest.fixture
def engine(index):
    store = Repository(":memory:")
    try:
        yield ResearchEngine(store, index)
    finally:
        store.close()


@pytest.mark.parametrize(
    ("question", "missing"),
    [
        ("2025年特斯拉中国市场交付多少辆车？", "中国"),
        ("比亚迪2032销量是多少？", "2032"),
        ("2032 比亚迪实际销量", "2032"),
        ("比亚迪 2025 年 10 月销量是多少？", "10月"),
        ("比亚迪 2025 年 12 月新能源汽车销量是多少？", "比亚迪"),
        ("比亚迪 2025-12 销量是多少？", "比亚迪"),
        ("2025 年 2 月中国新能源汽车销量是多少？", "2月"),
        ("特斯拉 2025 年 Q3 交付了多少辆汽车？", "第三季度"),
        ("2026 年全球电动汽车已实现的全年销量，不能使用预测。", "实际"),
        ("比较 H100 和 MI325X 的显存容量", "H100"),
        ("比较 H100 与 MI325X 的内存带宽", "H100"),
        ("2025 年，比亚迪和特斯拉在加拿大的纯电销量分别是多少？", "加拿大"),
        ("2025 年特斯拉上海工厂一共交付多少辆车？", "工厂"),
        ("如何评价 MI325X 的电价？", "电价"),
        ("2025 年蔚蓝林汽车的新能源车销量是多少？", "蔚蓝林汽车"),
        ("AMD MI325X 在浙江大学机房实测的每月平均电费是多少？", "浙江大学"),
        ("Willow 量子处理器在室温条件下运行时的逻辑错误率是多少？", "室温"),
        ("星浦芯片 C9 在 2034 年每秒能输出几个词元？", "C9"),
        ("Anthropic 团队在医疗检索任务中使用多智能体后的误诊率下降多少？", "误诊率"),
    ],
)
async def test_do_not_fill_specific_gaps_with_related_material(engine, question, missing):
    run = await engine.run(RunRequest(question=question, mode="offline"), raise_errors=True)
    assert run.outcome == "abstained" and not run.citations
    assert any(item.issue == "gap" and missing in item.reason for item in run.review.feedback)
    assert "840 token/s" not in run.report


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("What does RRF do in hybrid search?", "1/(k+rank)"),
        ("2025 年特斯拉第四季度实际生产了几辆，生产和交付一样吗？", "434358 辆"),
        ("特斯拉 2025Q4 交付了多少辆汽车？", "418227 辆"),
        ("中国 2025-12 新能源汽车销量是多少？", "171 万辆"),
        ("2026 年全球电动汽车销量预测为多少？", "2300 万辆"),
        ("2026 年全球电动汽车第一季度销量是多少？", "390 万辆"),
        ("2025 年中国充电基础设施有 2009.2 万个吗？", "2009.2 万个"),
        ("在 Willow 的表面码存储器实验中，增加码距对逻辑错误率有什么影响？", "0.143%"),
    ],
)
async def test_supported_constraints_still_answer(engine, question, answer):
    run = await engine.run(RunRequest(question=question, mode="offline"), raise_errors=True)
    assert run.outcome == "answered" and answer in run.report


@pytest.mark.parametrize(
    ("question", "expected", "unrelated"),
    [
        ("特斯拉 2025 年 Q4 交付了多少辆汽车？", "418227 辆", "1636129 辆"),
        ("中国 2025 年 12 月新能源汽车销量是多少？", "171 万辆", "全年纯电"),
        ("BNEF 的 2024 年纯电汽车电池包平均价格是多少？", "97 美元", "特斯拉"),
        ("AlphaQubit 的预训练与微调分别是什么？", "Sycamore", "TPU 8t"),
        ("Willow 的物理量子比特数量是多少？", "105 个量子比特", "中性原子"),
        ("Willow 码距 7 实验用了多少个物理量子比特？", "101 个物理量子比特", "铯原子"),
    ],
)
async def test_lead_citation_answers_specific_question(engine, question, expected, unrelated):
    run = await engine.run(RunRequest(question=question, mode="offline"), raise_errors=True)
    assert run.outcome == "answered"
    assert expected in run.report.split("## 执行摘要")[1].split("[1]")[0]
    assert unrelated not in run.report


def test_critic_checks_conflicting_observations_even_if_agent_selected_only_one(engine):
    s = engine.prepare(RunRequest(question="星浦芯片 B2 的吞吐量是多少？", mode="offline"))
    left, right = [
        h for h in engine.index.chunks if h.doc_id in {"lab-01", "lab-02"} and h.measurements
    ]
    s.observe([left, right], task_id="q1")
    s.claims = [Claim(text=left.text, task_id="q1", chunk_id=left.chunk_id)]
    review = check_evidence(s)
    assert not review.passed
    assert any(
        f.issue == "conflict" and set(f.chunk_ids) == {left.chunk_id, right.chunk_id}
        for f in review.feedback
    )


async def test_comparison_requires_correct_number_unit_direction_and_sources(engine):
    question = next(q for key, _, q in EXAMPLES if key == "chips")
    run = await engine.run(RunRequest(question=question, mode="offline"), raise_errors=True)
    events = engine.repository.events(run.trace_id)
    tools = [e["data"] for e in events if e["kind"] == "span_end" and e["data"]["kind"] == "tool"]
    assert [(s["agent"], s["name"]) for s in tools if s["agent"] != "Researcher"] == [
        ("Planner", "memory_read_write"),
        ("Writer", "python_safe_calc"),
        ("Writer", "python_safe_calc"),
        ("Runtime", "memory_read_write"),
    ]
    case = {"expected": "answer", "failures": 0, "facts": []}
    assert score_case(case, run, events, engine.index)["passed"]
    original = run.report
    for phrase, replacement in [
        ("相差 64 GB", "相差 65 GB"),
        ("相差 1.37 TB/s", "相差 1.37 GB/s"),
        ("高于", "低于"),
        ("[1][2]", "[2][1]"),
    ]:
        assert phrase in original
        run.report = original.replace(phrase, replacement, 1)
        score = score_case(case, run, events, engine.index)
        assert not score["passed"] and score["category"] == "引用不实"


@pytest.mark.parametrize(
    ("preference", "field"), [("最新优先", "published_at"), ("权威优先", "authority")]
)
async def test_preference_reorders_only_verified_sources(engine, preference, field):
    req = RunRequest(question=EXAMPLES[0][2], mode="offline")
    default = await engine.run(req, raise_errors=True)
    engine.repository.put_memory("preference", preference)
    preferred = await engine.run(req, raise_errors=True)
    assert preferred.review == default.review
    assert {c.chunk_id for c in preferred.citations} == {c.chunk_id for c in default.citations}
    assert getattr(preferred.citations[0], field) == max(
        getattr(c, field) for c in default.citations
    )
