"""校验真实文献卡、模拟冲突记录及索引片段之间的一致性。"""

from collections import Counter, defaultdict
from datetime import date
from urllib.parse import urlsplit

import pytest

from backend.rag import HybridIndex


@pytest.fixture(scope="module")
def index():
    return HybridIndex()


def test_reference_coverage_and_integrity(index):
    """模拟数据不计入五大主题的文献覆盖量。离线校验来源格式，不访问外部链接。"""
    docs = [d for d in index.documents if not d.synthetic]
    counts = Counter(d.topic for d in docs)
    assert counts.keys() >= {"agents", "rag", "chips", "ev", "quantum"}
    assert len(docs) >= 45 and min(counts.values()) >= 8
    assert len({d.id for d in docs}) == len({d.title for d in docs}) == len(docs)
    assert len({d.url for d in docs}) >= 45
    assert {date.fromisoformat(d.published_at).year for d in docs} >= {2024, 2025, 2026}
    paragraphs = set()
    for doc in docs:
        url = urlsplit(doc.url)
        assert url.scheme == "https" and url.hostname and not url.username, doc.id
        assert doc.source and doc.keywords and doc.authority > 0, doc.id
        assert len(doc.paragraphs) >= 3 and all(doc.paragraphs), doc.id
        for text in doc.paragraphs:
            assert text not in paragraphs, doc.id
            paragraphs.add(text)


def test_every_chunk_has_verifiable_provenance(index):
    """每段至少有一个切片，切片能精确回到原文而且段号从 1 开始。"""
    docs = {d.id: d for d in index.documents}
    assert len({c.chunk_id for c in index.chunks}) == len(index.chunks)
    assert {(c.doc_id, c.paragraph) for c in index.chunks} == {
        (d.id, n) for d in docs.values() for n in range(1, len(d.paragraphs) + 1)
    }
    for hit in index.chunks:
        doc = docs[hit.doc_id]
        assert hit.text in doc.paragraphs[hit.paragraph - 1]
        assert (hit.source, hit.url, hit.published_at) == (doc.source, doc.url, doc.published_at)
        assert hit.measurements == [m for m in doc.measurements if m.paragraph == hit.paragraph]


@pytest.mark.parametrize(
    "query,doc_id",
    [
        ("多智能体 深度研究 引用溯源", "agent-03"),
        ("BM25 向量检索", "rag-01"),
        ("MI325X", "chip-02"),
        ("比亚迪 2025", "ev-01"),
        ("Willow 量子纠错", "quantum-01"),
    ],
)
def test_known_sources_rank_near_top(index, query, doc_id):
    """确保不同领域的目标文档都能进入混合检索前三。"""
    assert doc_id in {h.doc_id for h in index.search(query, 3)}


def test_conflicting_records_are_isolated_and_retrievable(index):
    """冲突须来自同指标、同范围和同单位的不同值，且只有明确点名时才可检索。"""
    groups = defaultdict(set)
    for doc in index.documents:
        if not doc.synthetic:
            continue
        assert not doc.url and doc.measurements and "模拟" in doc.source
        entity = doc.keywords[0]
        for m in doc.measurements:
            text = doc.paragraphs[m.paragraph - 1]
            assert entity in text and f"{m.value:g}" in text and m.unit in text
            groups[entity, m.metric, m.scope, m.unit].add(m.value)
    assert len(groups) >= 2
    for (entity, metric, scope, unit), expected in groups.items():
        assert len(expected) >= 2
        assert not any(h.synthetic for h in index.search(metric, len(index.chunks)))
        observed = {
            m.value
            for h in index.search(entity + metric)
            for m in h.measurements
            if (m.metric, m.scope, m.unit) == (metric, scope, unit)
        }
        assert observed == expected
