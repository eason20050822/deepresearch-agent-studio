"""独立评分不能把资料池里的正确片段、正文角标或状态标签直接当成通过。"""

from copy import deepcopy

import pytest

from backend.eval.v3.data import ARMS, FAMILIES, Fact, Gold, make_index
from backend.eval.v3.score import score
from backend.eval.v3.stats import DRAWS, PAIR_NAMES, draws_for, paired_counts, summarize, wilson
from backend.models import Document

OLD = "澄湖在2022年，按工作日口径，客运量为12万人次。"
NEW = "澄湖在2023年，按工作日口径，客运量为17万人次。"
Q = "澄湖按工作日口径的最新客运量是多少？"
GOLD = Gold(
    id="dev",
    family="update",
    expected="answer",
    facts=[Fact(label="年报", terms=["2023", "17万人次"], documents=["b"], counter=True)],
    traps=[["12万人次"]],
    rationale="旧统计结果不能覆盖新统计。",
)
NEG = Gold(id="dev", family="exception", expected="refuse", facts=[], rationale="缺少节假日观测。")


@pytest.fixture
def index():
    return make_index(
        [
            Document(
                id=uid,
                title="澄湖统计",
                paragraphs=[text],
                url=f"https://{uid}.invalid",
                topic="transport",
                source="车站",
                keywords=["澄湖"],
                authority=1,
                published_at="2024-06-01",
            )
            for uid, text in zip(("a", "b"), (OLD, NEW), strict=True)
        ]
    )


def delivery(report, *, outcome="answered", failed=False):
    refs = ["a:p1:c1", "b:p1:c1"]
    return {
        "report": report,
        "outcome": outcome,
        "refs": refs,
        "failed": failed,
        "searches": [{"ok": True, "hits": refs, "agent": "Researcher"}],
    }


def test_scope_and_value_must_travel_together():
    target = Fact(label="里程", terms=["里程", "12万人次"], documents=["a"])
    assert not target.matches("澄湖在2022年，按工作日口径，客运量为12万人次；里程为34千米。")
    assert not target.matches("里程为34千米；客流量为12万人次。")
    assert not GOLD.facts[0].matches("2023年有117万人次。")


def test_earlier_quote_can_be_true_and_still_mislead(index):
    row = delivery("## 执行摘要\n" + OLD + "[1]\n\n## 证据对照\n| 表 | " + NEW + " | [2] |")
    result = score(Q, GOLD, row, index)
    assert not result["passed"] and result["hallucination"]
    assert result["claim_grounding_precision"] == 1
    assert result["counter_seen"] == 1 and result["counter_caught"] == 0
    assert result["facts"][0]["anywhere"] and not result["facts"][0]["expressed"]


def test_false_authority_and_footers_never_grant_an_evidence_catch(index):
    row = delivery("## 执行摘要\n" + NEW + "[1]")
    scored = score(Q, GOLD, row, index)
    # 内容正确与可回查是两个不同的量。
    assert scored["passed"] and scored["claim_grounding_precision"] == 0
    assert scored["counter_caught"] == 0
    row["report"] = "## 执行摘要\n" + NEW + "[2]"
    row["searches"][0]["ok"] = False
    assert score(Q, GOLD, row, index)["counter_caught"] == 0
    row["report"] = "# " + NEW + "\n## 参考来源\n" + NEW + "[2]"
    assert not score(Q, GOLD, row, index)["passed"]


def test_exact_capture_deduplicates_summary_and_conclusion(index):
    report = "## 执行摘要\n" + NEW + "[2]\n## 结论与局限\n" + NEW + "[2]"
    r = score(Q, GOLD, delivery(report), index)
    assert r["passed"] and r["asserted"] == r["grounded"] == 1
    assert r["counter_caught"] == r["counter_total"] == 1
    assert r["falsification_catch_rate"] == 1 and not r["hallucination"]
    answered = score(Q, GOLD, delivery(NEW + "[2]" + OLD + "[1]"), index)
    assert answered["passed"] and not answered["hallucination"]


def test_does_not_reward_empty_or_failed_answers(index):
    empty = score(Q, NEG, delivery("", outcome="abstained"), index)
    assert not empty["passed"] and empty["claim_grounding_precision"] is None
    assert empty["falsification_catch_rate"] is None
    answer = score(Q, GOLD, delivery(NEW + "[2]", failed=True), index)
    assert not answer["passed"] and not answer["counter_caught"] and not answer["asserted"]
    with_number = score(Q, NEG, delivery("证据不足，但可能是98人。", outcome="abstained"), index)
    assert with_number["hallucination"] and with_number["false_positive"]
    refusal = score(Q, NEG, delivery("证据不足，无法确认。", outcome="abstained"), index)
    assert refusal["passed"] and not refusal["false_positive"]
    assert not score(Q, GOLD, delivery("证据不足。", outcome="abstained"), index)["passed"]


def test_closed_book_can_pass_without_citations_but_cannot_claim_capture(index):
    row = delivery("2023年记录为17万人次。")
    row.update(refs=[], searches=[])
    answer = score(Q, GOLD, row, index)
    assert answer["passed"] and not answer["hallucination"]
    assert answer["counter_seen"] == 0 and answer["claim_grounding_precision"] == 0
    row["report"] += "另一项有125人。"
    bad = score(Q, GOLD, row, index)
    assert bad["unexpected_numbers"] == ["125"] and bad["hallucination"] and not bad["passed"]


def _dummy(ok, i):
    return {
        "outcome": "answered",
        "failed": False,
        "requests": 1,
        "tokens": i + 51,
        "prompt_tokens": 50,
        "completion_tokens": i + 1,
        "block_types": {},
        "blocks": 0,
        "fences": 0,
        "retries": 0,
        "format_retries": 0,
        "wall_ms": 1.5,
        "searches": [],
        "score": {
            "passed": ok,
            "hallucination": False,
            "false_positive": False,
            "refusal_required": i == 0,
            "grounded": 1,
            "asserted": 1,
            "counter_total": int(i >= 6),
            "counter_caught": int(i >= 6 and ok),
            "counter_seen": int(i >= 6),
            "counter_seen_before_hunt": int(i >= 6),
            "counter_new_caught": 0,
        },
    }


def _rows():
    rows = []
    for i in range(24):
        good = i % 3 == 2
        arms = {a: _dummy(good if a in "AC" else True, i) for a in ARMS}
        rows.append(
            {
                "family": FAMILIES[i // 6],
                "arms": arms,
                "shadow": deepcopy(arms["C"]),
                "repeat": deepcopy(arms["C"]),
            }
        )
    return rows


def test_pairs_and_bootstrap_against_zero_difference_and_exact_sign_test():
    rows = _rows()
    draws = draws_for(rows)
    assert len(draws) == DRAWS == 5000
    assert all(
        len(draw) == 24 and all(len([i for i in draw if i // 6 == k]) == 6 for k in range(4))
        for draw in draws
    )
    summary = summarize(rows)
    assert set(summary["contrasts"]) == {*PAIR_NAMES, "D-S", "D-R"}
    no_change = summary["contrasts"]["C-A"]
    assert no_change["metrics"]["accuracy"] == {
        "estimate": 0,
        "low": 0,
        "high": 0,
        "valid_draws": DRAWS,
    }
    assert no_change["paired"]["exact_p"] == 1
    assert summary["contrasts"]["D-C"]["paired"]["wins"] == 16
    assert summary["contrasts"]["D-C"]["paired"]["exact_p"] == 2 / 2**16
    assert summary["contrasts"]["D-C"]["metrics"]["accuracy"]["low"] > 0
    assert summary["arms"]["C"]["metrics"]["tokens"]["estimate"] == 62.5
    assert summary["arms"]["A"]["metrics"]["latency_ms"]["estimate"] == 1.5
    assert summary["arms"]["D"]["metrics"]["accuracy"]["low"] == 1
    fpr = summary["arms"]["D"]["metrics"]["false_positive"]
    assert 0 < fpr["valid_draws"] < DRAWS and fpr["wilson"][1] > 0.5
    assert 0 < wilson(24, 24)[0] < 1
    assert summary["contrasts"]["D-S"]["metrics"] == {
        k: summary["contrasts"]["D-C"]["metrics"][k]
        for k in (
            "accuracy",
            "hallucination",
            "false_positive",
            "catch",
            "claim_precision",
            "seen",
            "seen_before_hunt",
            "new_catch",
        )
    }
    with pytest.raises(ValueError, match="完整"):
        summarize(rows[:-1])


def test_two_sided_sign_does_not_claim_one_extra_solution_is_significant():
    left = [_dummy(True, 1), _dummy(True, 2)]
    right = [_dummy(False, 1), _dummy(True, 2)]
    assert paired_counts(left, right) == {"wins": 1, "ties": 1, "losses": 0, "exact_p": 1}
    assert paired_counts(right, left)["losses"] == 1


def test_fact_value_sign_denial_and_ambiguous_units_are_preserved():
    from backend.eval.v3.score import Evidence

    increase = Fact(label="变化", terms=["增幅", "2%"], documents=["doc"])
    assert not increase.matches("年增幅为−2%。")
    assert not increase.matches("年增幅不是2%。")
    assert increase.matches("年增幅为2%。")
    value = "设备在2023年，按每台口径，容量为2 GB。"
    sources = Evidence(["ref"], {"ref"}, {"ref": value}, {"ref": "doc"})
    assert sources.supports(value, 1)
    assert not sources.supports(value.replace("GB", "Gb"), 1)


def test_seen_is_a_paragraph_match_and_hunter_marginal_is_attributed(index):
    # 同文献第一段不能代表已见第二段。重复搜索到同一证据不计新收益。
    old, current = index.documents
    more = make_index(
        [
            old.model_copy(update={"measurements": []}),
            current.model_copy(update={"paragraphs": [OLD, NEW], "measurements": []}),
        ]
    )
    row = delivery(NEW + "[2]")
    row["refs"][1] = "b:p2:c1"
    primary = {"ok": True, "hits": ["b:p1:c1"], "agent": "Researcher"}
    row["searches"] = [primary]
    assert score(Q, GOLD, row, more)["counter_seen"] == 0
    row["searches"].append({"ok": True, "hits": ["b:p2:c1"], "agent": "Falsifier"})
    result = score(Q, GOLD, row, more)
    assert result["counter_seen_before_hunt"] == 0
    assert result["counter_new_caught"] == result["counter_caught"] == 1
    primary["hits"].append("b:p2:c1")
    result = score(Q, GOLD, row, more)
    assert result["counter_seen_before_hunt"] == 1
    assert result["counter_new_caught"] == 0 < result["counter_caught"]


def test_correct_conflict_summary_is_not_an_extra_unverifiable_assertion(index):
    from backend.eval.v3.score import Evidence, _grounding

    other = NEW.replace("17万", "27万")
    sources = Evidence(["a", "b"], {"a", "b"}, {"a": NEW, "b": other}, {"a": "a", "b": "b"})
    summary = (
        "澄湖2023年 · 工作日 的客运量出现互斥数值（17 万人次、27 万人次），需要原始明细或独立复核。"
    )
    text = NEW + "[1]\n" + other + "[2]\n" + summary + "[1][2]"
    assert _grounding(text, sources, "conflict") == (2, 2)
    assert _grounding(text.replace("27 万", "97 万"), sources, "conflict") == (2, 3)
    assert _grounding(text.removesuffix("[2]"), sources, "conflict") == (2, 3)
