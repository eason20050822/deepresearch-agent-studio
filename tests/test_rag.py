"""小语料固定样本，独立于演示文档和评测题库。"""

import math

import pytest

from backend.models import Document, Measurement
from backend.rag import HybridIndex, rrf, split_paragraph, tokenize


def document(uid: str, *paragraphs: str, **metadata) -> Document:
    return Document(
        id=uid,
        topic="test",
        title="样本",
        published_at="2025-05-07",
        source="研究组",
        url="",
        authority=metadata.pop("authority", 0.9),
        keywords=metadata.pop("keywords", []),
        paragraphs=list(paragraphs),
        **metadata,
    )


def test_bilingual_tokenization_and_chunk_boundaries():
    assert tokenize("ＢＭ２５，向量检索 H100 5.7%") == [
        "bm25",
        "向量",
        "量检",
        "检索",
        "h100",
        "5.7",
    ]
    text = "甲" * 15 + "。" + "乙" * 25
    parts = list(split_paragraph(text, size=20, overlap=4))
    assert parts[0].endswith("。")
    assert all(len(part) <= 20 for part in parts)
    assert parts[0] + "".join(part[4:] for part in parts[1:]) == text
    with pytest.raises(ValueError):
        list(split_paragraph(text, size=20, overlap=20))


def test_provenance_measurements_and_search_isolation():
    measurement = Measurement(metric="相对增长", scope="甲", value=6, unit="%", paragraph=2)
    index = HybridIndex(
        [document("d", "甲" * 300, "本期相对增长 6%。", measurements=[measurement])]
    )
    assert [c.chunk_id for c in index.chunks] == ["d:p1:c1", "d:p1:c2", "d:p2:c1"]
    assert not index.chunks[0].measurements
    hit = index.search("相对增长")[0]
    assert (hit.paragraph, hit.measurements) == (2, [measurement])
    hit.measurements[0].value = 42
    assert index.search("相对增长")[0].measurements[0].value == 6
    assert index.chunks[-1].score == 0


def test_bm25_rrf_exact_scores_and_cross_language_recall():
    index = HybridIndex([document("a", "向量"), document("b", "广告")])
    hit = index.search("向量", mode="bm25")[0]
    # 两篇同长正文，都只有一个额外的标题词；命中文档 tf=1，长度惩罚抵消。
    assert hit.score == hit.bm25 == pytest.approx(math.log(2))
    assert hit.ranks == {"bm25": 1, "vector": 1}
    assert hit.rrf == pytest.approx(2 / 61)
    assert index.search("embedding", mode="bm25") == []
    match = index.search("embedding", mode="vector")[0]
    assert 0 < match.score == match.vector <= 1
    assert match.doc_id == "a" and match.matched_terms == ["~稠密"]
    assert match.rrf == pytest.approx(1 / 61)
    assert index.search("embedding", mode="rrf")[0].score == match.rrf


def test_rrf_favors_consensus_without_duplicate_votes():
    totals = rrf([["x", "x", "y"], ["y", "z"]])
    assert totals == pytest.approx({"x": 1 / 61, "y": 1 / 62 + 1 / 61, "z": 1 / 62})
    with pytest.raises(ValueError):
        rrf([], k=-1)


def test_authority_breaks_lexical_ties_but_cannot_create_a_match():
    index = HybridIndex(
        [
            document("low", "电动汽车交付量", authority=0.2),
            document("high", "电动汽车交付量", authority=0.99),
            document("other", "香蕉", authority=1),
        ]
    )
    assert [h.doc_id for h in index.search("交付量")] == ["high", "low"]
    assert index.search("无人宇航") == index.search(" ") == index.search("交付量", 0) == []
    with pytest.raises(ValueError):
        index.search("交付量", mode="unexpected")
    with pytest.raises(ValueError):
        HybridIndex(index.documents * 2)


@pytest.mark.parametrize("mode", ["bm25", "vector", "rrf", "hybrid"])
def test_synthetic_samples_require_explicit_entity(mode):
    index = HybridIndex(
        [document("lab", "梅林车企交付量 20 辆", synthetic=True, keywords=["梅林车企"])]
    )
    assert index.search("交付量", mode=mode) == []
    assert index.search("梅林车企交付量", mode=mode)[0].synthetic
    assert HybridIndex([]).search("任意", mode=mode) == []
