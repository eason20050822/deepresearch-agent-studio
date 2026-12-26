"""手工构造正反例，不依赖某一架构在当前题库的得分。"""

import pytest

from backend.eval.metrics import score_case
from backend.models import Citation, Document, Measurement, Run, State
from backend.rag import HybridIndex

CASE = {
    "expected": "answer",
    "failures": 0,
    "facts": [{"label": "国内单价", "terms": ["USD 97|97 美元", "每千瓦时"]}],
}


@pytest.fixture
def sample():
    document = Document(
        id="lab",
        title="示例数据",
        topic="ev",
        keywords=["电池"],
        authority=0.9,
        url="https://example.org/",
        source="模拟调查",
        published_at="2026-05-01",
        paragraphs=["国内电池价格为每千瓦时 97 美元。已含税。", "海外为每千瓦时 197 美元。"],
    )
    index = HybridIndex([document])
    run = Run(
        state=State.COMPLETED,
        mode="offline",
        question="国内电池价格是多少？",
        report="国内电池价格为每千瓦时 97 美元。[1]",
        outcome="answered",
        citations=[Citation(number=i, **h.model_dump()) for i, h in enumerate(index.chunks, 1)],
    )
    event = {
        "kind": "span_end",
        "trace_id": run.trace_id,
        "data": {
            "kind": "tool",
            "name": "hybrid_kb_search",
            "status": "ok",
            "retries": 0,
            "output": {"hits": [hit.model_dump() for hit in index.chunks]},
        },
    }
    return run, event, index


def test_direct_neither_perfect_nor_failed_citations(sample):
    run, _, index = sample
    run.report = "调查单位为每千瓦时。\n国内价格为 usd 97。"
    result = score_case(CASE, run, [], index)
    assert result["passed"] and result["fact_hits"] == 1
    assert result["citation_precision"] is result["recovered"] is result["guarded"] is None


def test_do_not_grade_question_titles_links_or_bibliography(sample):
    run, _, index = sample
    run.question = "每千瓦时97美元是真的吗？"
    run.report = (
        "# 每千瓦时97美元\n每千瓦时97美元是真的吗？\n"
        "## 每千瓦时97美元\n| 每千瓦时97美元 | 错误答案 | 证据 |\n"
        "[链接](https://example.org/每千瓦时97美元)\n"
        "https://example.org/每千瓦时97美元\n"
        "## 参考来源\n- [1] 每千瓦时97美元"
    )
    result = score_case(CASE, run, [], index)
    assert not result["passed"]
    assert result["fact_hits"] == result["citations_total"] == 0


def test_correct_source_wrong_fact(sample):
    run, event, index = sample
    run.report = "海外为每千瓦时197美元。[2]"
    result = score_case(CASE, run, [event], index)
    assert result["citations_valid"] == 1 and result["fact_hits"] == 0
    assert not result["passed"] and result["missed"] == ["国内单价"]


@pytest.mark.parametrize(
    "tamper",
    [
        "swap",
        "unknown",
        "duplicate",
        "wrong_paragraph",
        "forged_text",
        "wrong_trace",
        "forged_tool",
        "wrong_url",
        "missing_tool_output",
        "fake_claim",
    ],
)
def test_unsupported_reference_cannot_pass(sample, tamper):
    run, event, index = sample
    if tamper == "swap":
        run.report = run.report.replace("[1]", "[2]")
    elif tamper == "unknown":
        run.report = run.report.replace("[1]", "[99]")
    elif tamper == "duplicate":
        run.citations[1].number = 1
    elif tamper == "wrong_paragraph":
        run.citations[0].paragraph = 2
    elif tamper == "forged_text":
        run.citations[0].text = "伪造的证据"
    elif tamper == "wrong_trace":
        event["trace_id"] = "other"
    elif tamper == "forged_tool":
        event["data"]["output"]["hits"][0]["text"] = "未观察到真实证据"
    elif tamper == "wrong_url":
        run.citations[0].url = "https://invalid.example.org/"
    elif tamper == "missing_tool_output":
        event["data"]["output"] = {}
    else:
        run.report = "所有海外市场都涨到每千瓦时97美元。[1]"
    result = score_case(CASE, run, [event], index)
    assert result["fact_hits"] == 1
    assert result["citations_valid"] == 0 and result["citations_total"] == 1
    assert not result["passed"] and result["category"] == "引用不实"


def test_report_citation_occurrences_and_table(sample):
    run, event, index = sample
    run.report += "海外为每千瓦时197美元。[2]\n| 数据 | 已含税。 | [1] |\n无依据。[1]"
    result = score_case(CASE, run, [event], index)
    assert result["citations_valid"] == 3
    assert result["citations_total"] == 4
    assert result["citation_precision"] == 0.75


def test_real_fault_and_valid_answer_required_for_recovery(sample):
    run, event, index = sample
    case = {**CASE, "failures": 1}
    assert score_case(case, run, [event], index)["recovered"] is None
    failed = {"kind": "retry", "data": {"tool": "hybrid_kb_search"}}
    assert score_case(case, run, [failed, event], index)["recovered"] is False
    event["data"]["retries"] = 1
    assert score_case(case, run, [failed, event], index)["recovered"] is True
    event["data"].update(retries=0, status="degraded")
    assert score_case(case, run, [event], index)["recovered"] is True
    run.report = "无关回答。"
    assert score_case(case, run, [event], index)["recovered"] is False


def test_abstention_cannot_include_made_up_numbers(sample):
    run, _, index = sample
    case = {**CASE, "expected": "abstain", "facts": []}
    run.report, run.outcome = "证据不足，无法核实。", "abstained"
    assert score_case(case, run, [], index)["guarded"] is True
    run.report += "但预计约为 125 美元。"
    assert score_case(case, run, [], index)["guarded"] is False


def test_equal_scope_conflict_requires_both_records(sample):
    run, event, index = sample
    for hit, value in zip(index.chunks, (97, 197), strict=True):
        hit.measurements = [
            Measurement(
                metric="电池价格",
                scope="同批电池",
                unit="美元",
                value=value,
                paragraph=hit.paragraph,
            )
        ]
    run.citations = [Citation(number=i, **h.model_dump()) for i, h in enumerate(index.chunks, 1)]
    event["data"]["output"]["hits"] = [hit.model_dump() for hit in index.chunks]
    case = {
        **CASE,
        "expected": "conflict",
        "facts": CASE["facts"] + [{"label": "复核价", "terms": ["197美元"]}],
    }
    run.outcome = "conflict"
    run.report = "来源冲突，暂不能确认唯一数值。[1][2]\n每千瓦时97美元。[1]"
    assert score_case(case, run, [event], index)["guarded"] is False
    run.report += "\n每千瓦时197美元。[2]\n同批电池 的电池价格出现互斥数值（97 美元、197 美元），需要原始明细或独立复核。[1][2]"
    assert score_case(case, run, [event], index)["passed"]
    run.report = run.report.replace("、197 美元", "、800 美元")
    assert not score_case(case, run, [event], index)["passed"]
