"""时间区间与数值运算应当分流。"""

import pytest

from backend.core.engine import ResearchEngine
from backend.core.researcher import _expression
from backend.models import RunRequest
from backend.storage import Repository


@pytest.mark.parametrize("text", ["2024-2026 年算力趋势", "2024-03 价格", "MI325X 的带宽"])
def test_avoid_accidental_date_extraction(text):
    assert _expression(text) is None


@pytest.mark.parametrize(
    "question,answer",
    [
        ("计算 2+3", "**5**"),
        ("复算 (150-100)/100*100", "**50.0**"),
        ("请计算一下 (125-100)/100*100 等于多少？", "**25.0**"),
        ("帮我算一下：15*12", "**180**"),
        ("计算 1/0", None),
    ],
)
async def test_no_corpus_distraction_for_arithmetic(question, answer):
    store = Repository(":memory:")
    try:
        engine = ResearchEngine(store)
        result = await engine.run(RunRequest(question=question, mode="offline"), raise_errors=True)
        assert not result.citations
        if answer:
            assert result.outcome == "answered" and answer in result.report
        else:
            assert result.outcome == "abstained" and "算式无效" in result.report
    finally:
        store.close()
