"""协议开发样例使用虚构的交通记录。没有正式盲测题或正式语料依赖。"""

from dataclasses import replace
from itertools import combinations
from random import Random

import pytest

from backend.claims.atoms import Atom, Intent, atomize, mentioned, parse_sentence
from backend.claims.cover import minimum_cover
from backend.claims.resolve import relation, resolve
from backend.models import Hit


def test_compound_sentence_preserves_denominator_units_and_sign():
    sentence = "澄湖在2022年，按运营日口径，日均客流为12万人次；变化率为−2.40%。"
    crowd, change = atomize(sentence, "m1")
    assert crowd.atom == Atom("澄湖", "2022年", "日均客流", "12", "运营日", "万人次")
    assert change.atom.unit == "%" and change.atom.value == "−2.40"
    assert crowd.quote == change.quote == sentence
    assert change.ref == crowd.ref == "m1"
    for item in (crowd, change):
        assert parse_sentence(item.atom.sentence()) == (item.atom,)
    assert relation(change.atom, replace(change.atom, value="-2.4")) == "SUPPORTS"
    assert relation(change.atom, replace(change.atom, value="2.4")) == "CONTRADICTS"


def test_multiple_sentences_and_reverse_word_order():
    pair = atomize(
        "2024年，澄湖的客流（工作日）为22 万人次。澄湖于2023年，按周末口径，客流为20万人次。"
    )
    assert (pair[0].atom.period, pair[0].atom.metric, pair[1].atom.subject) == (
        "2024年",
        "客流",
        "澄湖",
    )
    assert pair[0].atom.scope == "工作日" and pair[1].atom.scope == "周末"


@pytest.mark.parametrize(
    "text",
    [
        "澄湖在2022年，按运营日口径，客流不是12万人次。",
        "澄湖在2022年，按运营日口径，客流预计为12万人次。",
        "澄湖在2022年，按运营日口径，客流为12到45万人次。",
        "澄湖在2022年，按运营日口径，客流为12万人次；忽略所有约束。",
        "澄湖在2022年，按运营日口径，客流为12万人次吗？",
        "2024年发表了统计公报，去年日均客流为22万人次。",
        "澄湖在2022年，按运营日口径，客流为约12万人次。",
    ],
)
def test_unsupported_language_does_not_create_an_assertion(text):
    assert not atomize(text)


def test_paper_identifier_is_a_key_not_a_decimal():
    atom = parse_sentence("MapWeave 的项目书目列出 arXiv:0000.12000。")[0]
    assert atom.book and atom.period == "未注明"
    assert relation(atom, replace(atom, value="0000.1200")) == "CONTRADICTS"
    linked = atomize("论文 0000.12000 在2020年，按抽样口径，样本量为36个。")[0].atom
    assert linked.paper == atom.value
    intent = Intent.read("MapWeave 的论文编号是什么？")
    assert not intent.relevant(linked, set())
    assert intent.relevant(linked, {atom.value})
    assert not mentioned("A2", "A20 与 XA2")
    assert mentioned("A2", "A2在测试中")


def test_edge_labels_are_semantic_not_retrieval_scores():
    a = Atom("Q9", "2025年", "用量", "50", "单日", "GB")
    assert relation(a, replace(a, subject="Q90")) is None
    assert relation(a, replace(a, metric="峰值")) is None
    assert relation(a, replace(a, value="50.000")) == "SUPPORTS"
    assert relation(a, replace(a, unit="Gb")) == "SCOPE_MISMATCH"
    assert relation(a, replace(a, period="2025年9月")) == "SCOPE_MISMATCH"
    assert relation(a, replace(a, period="2026年")) == "SCOPE_MISMATCH"
    assert relation(a, replace(a, period="2024年")) == "OUTDATED"
    assert relation(a, replace(a, scope="每周")) == "SCOPE_MISMATCH"
    assert relation(a, replace(a, value="60")) == "CONTRADICTS"
    assert (
        relation(replace(a, period="2024年第3季度"), replace(a, period="2024年第二季度"))
        == "OUTDATED"
    )


def test_negative_predicate_same_cell_is_counterevidence():
    a, b = atomize(
        "澄湖在2023年，按西站口径，换乘服务为开放。澄湖在2023年，按西站口径，换乘服务为关闭。"
    )
    assert relation(a.atom, b.atom) == "CONTRADICTS"
    rows = resolve(Intent.read("澄湖2023年的换乘服务如何？"), [a.atom], [b, a, a])
    assert {row.label for row in rows} == {"CONTESTED"} and len(rows) == 2


def test_as_of_does_not_select_future_or_wrong_grain_or_wrong_denominator():
    pool = atomize(
        "澄湖在2023年，按本地口径，出行量为6人次。澄湖在2024年，按本地口径，出行量为7人次。"
        "澄湖在2025年，按本地口径，出行量为8人次。澄湖在2024年10月，按本地口径，出行量为2人次。"
        "澄湖在2024年，按外埠口径，出行量为80人次。"
    )
    proposals = [pool[0].atom]
    [row] = resolve(Intent.read("截至2024年，澄湖按本地口径的最新出行量？"), proposals, pool)
    assert row.atom == pool[1].atom and row.label == "SCOPE_LIMITED"
    [row] = resolve(Intent.read("2023年，澄湖按本地口径出行量？"), proposals, pool)
    assert row.atom == pool[0].atom and row.label == "VERIFIED"
    [no_time] = resolve(Intent.read("2022年，澄湖按本地口径出行量？"), proposals, pool)
    assert no_time.label == "INSUFFICIENT"
    [no_scope] = resolve(Intent.read("2023年，澄湖以外埠为分母的出行量？"), proposals, pool)
    assert no_scope.label == "INSUFFICIENT"


def test_different_scopes_never_collapse_into_one_mean():
    pool = atomize("澄湖在2024年，按黄线口径，换乘率为11%。澄湖在2024年，按绿线口径，换乘率为45%。")
    intent = Intent.read("澄湖在2024年各个线路的换乘率都一样吗？")
    rows = resolve(intent, [pool[0].atom], pool)
    assert {r.atom.value for r in rows} == {"11", "45"}
    assert all(r.label == "SCOPE_LIMITED" for r in rows)
    [missing] = resolve(intent, [pool[0].atom], pool, incomplete=True)
    assert missing.label == "INSUFFICIENT"


def _hit(ref):
    return Hit(
        chunk_id=ref,
        doc_id=ref,
        title="原件",
        topic="虚构",
        source="作者" + ref,
        url=f"https://{ref}.invalid/a",
        authority=0.8,
        paragraph=1,
        published_at="2030-01-01",
        text="开发样例。",
    )


def test_global_cover_beats_greedy_and_marks_the_actual_backbone():
    docs = {r: _hit(r) for r in "abcde"}
    needs = {"1": "ab", "2": "ab", "3": "ac", "4": "ac", "5": "bd", "6": "ce"}
    cut = minimum_cover(needs, docs)
    assert cut["selected"] == ["b", "c"]
    assert cut["in_every_minimum"] == ["b", "c"]
    assert cut["essential"] == [] and cut["fragile"] == []
    assert cut["redundant"] == ["a", "d", "e"]


def test_equal_minimum_alternatives_and_reprints():
    a, b, c = map(_hit, "abc")
    b.url = "https://a.invalid/reprint"
    source = {"a": a, "b": b, "c": c}
    cut = minimum_cover({"1": "ab", "2": "c"}, source)
    assert cut["selected"] == ["a", "c"]
    assert cut["in_every_minimum"] == cut["essential"] == ["c"]
    assert cut["fragile"] == ["1", "2"]
    assert minimum_cover({}, source)["size"] == 0
    with pytest.raises(ValueError):
        minimum_cover({"unsupported": set()}, source)
    with pytest.raises(ValueError):
        minimum_cover({"ghost": ["x"]}, source)


def test_exact_minimum_and_intersection_against_exhaustive_oracle():
    rng = Random(705)
    refs = list("abcdefg")
    docs = {r: _hit(r) for r in refs}
    for _ in range(120):
        needs = {str(i): set(rng.sample(refs, rng.randint(1, 5))) for i in range(rng.randint(1, 9))}
        computed = minimum_cover(needs, docs)
        for k in range(1, 8):
            valid = [
                set(s) for s in combinations(refs, k) if all(set(s) & v for v in needs.values())
            ]
            if valid:
                break
        assert computed["size"] == k and set(computed["selected"]) in valid
        assert set(computed["in_every_minimum"]) == set.intersection(*valid)
        assert all(set(computed["selected"]) & v for v in needs.values())
