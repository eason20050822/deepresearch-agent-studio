"""一次建库，多任务只读。所有检索分数均可从片段、分词和排名重新算出。"""

from __future__ import annotations

import math
from array import array
from collections import Counter
from collections.abc import Hashable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import TypeAdapter

from backend.models import Document, Hit

from .text import concepts, normalize, split_paragraph, tokenize

_DATA = Path(__file__).resolve().parents[1] / "data"
_ID = TypeVar("_ID", bound=Hashable)


def rrf(rankings: Iterable[Iterable[_ID]], k: int = 60) -> dict[_ID, float]:
    """融合互不可比的分值。每路从 1 开始排名，同一 ID 在同一路只投一次票。"""
    if k < 0:
        raise ValueError("RRF 的 k 必须非负")
    totals: Counter[_ID] = Counter()
    for ranking in rankings:
        for rank, key in enumerate(dict.fromkeys(ranking), 1):
            totals[key] += 1 / (k + rank)
    return dict(totals)


def _load_documents() -> list[Document]:
    adapter = TypeAdapter(list[Document])
    docs = []
    for path in sorted(_DATA.glob("*.json")):
        docs.extend(adapter.validate_json(path.read_bytes()))
    if not docs:
        raise ValueError("backend/data 中没有可索引的研究文档")
    return docs


def _chunks(doc: Document) -> Iterator[Hit]:
    for number, paragraph in enumerate(doc.paragraphs, 1):
        for part, text in enumerate(split_paragraph(paragraph), 1):
            yield Hit(
                chunk_id=f"{doc.id}:p{number}:c{part}",
                doc_id=doc.id,
                title=doc.title,
                topic=doc.topic,
                published_at=doc.published_at,
                authority=doc.authority,
                url=doc.url,
                source=doc.source,
                paragraph=number,
                text=text,
                synthetic=doc.synthetic,
                measurements=[m for m in doc.measurements if m.paragraph == number],
            )


@dataclass
class _Features:
    body: set[str]
    counts: Counter[str]
    length: float
    aliases: set[str]


def _features(chunk: Hit, doc: Document) -> _Features:
    counts = Counter(tokenize(chunk.text))
    body = set(counts)
    # 每个标题词和关键词只加半次，既能召回后续段落，又不让元数据淹没原文。
    header = " ".join([doc.title, *doc.keywords])
    for term in set(tokenize(header)):
        counts[term] += 0.5
    aliases = concepts(header + " " + chunk.text, set(counts))
    return _Features(body, counts, sum(counts.values()), aliases)


class _Vectors:
    """每个词或同义概念占一维。段落是稠密数组，查询只访问非零坐标。"""

    def __init__(self, features: list[_Features]):
        df: Counter[str] = Counter()
        for f in features:
            df.update(set(f.counts) | f.aliases)
        self.axes = {term: index for index, term in enumerate(sorted(df))}
        self.idf = {term: 1 + math.log((len(features) + 1) / (n + 1)) for term, n in df.items()}
        self.rows = []
        for f in features:
            row = array("f", [0.0]) * len(self.axes)
            for index, value in self.project(f.counts, f.aliases).items():
                row[index] = value
            self.rows.append(row)

    def project(self, counts: Counter[str], aliases: set[str]) -> dict[int, float]:
        weights = {
            self.axes[term]: math.sqrt(tf) * self.idf[term]
            for term, tf in counts.items()
            if term in self.axes
        }
        # 同义概念按 2 倍权重加入，让英文查询也能召回只含中文术语的段落。
        for concept in aliases:
            if concept in self.axes:
                weights[self.axes[concept]] = 2 * self.idf[concept]
        # fsum 避免容器遍历顺序随 Python 哈希种子变化而影响近似平局。
        norm = math.sqrt(math.fsum(w * w for w in weights.values()))
        return {i: w / norm for i, w in weights.items()}

    def cosine(self, i: int, query_vec: dict[int, float]) -> float:
        # 双方已做 L2 归一化，余弦相似度等于点积。
        row = self.rows[i]
        return min(1.0, math.fsum(row[axis] * weight for axis, weight in query_vec.items()))


class HybridIndex:
    def __init__(self, documents: list[Document] | None = None):
        self.documents = _load_documents() if documents is None else list(documents)
        self._by_id = {doc.id: doc for doc in self.documents}
        if len(self._by_id) != len(self.documents):
            raise ValueError("文档 ID 重复，无法唯一定位引用")
        self.chunks = [chunk for doc in self.documents for chunk in _chunks(doc)]
        self._features = [_features(c, self._by_id[c.doc_id]) for c in self.chunks]
        self._vectors = _Vectors(self._features)

        n = len(self.chunks)
        self._avg_len = sum(f.length for f in self._features) / max(1, n) or 1.0
        df: Counter[str] = Counter()
        for f in self._features:
            df.update(f.counts.keys())
        self._idf = {
            term: math.log(1 + (n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()
        }

    def _bm25(self, f: _Features, terms: set[str]) -> float:
        k1, b = 1.5, 0.75
        length_penalty = k1 * (1 - b + b * f.length / self._avg_len)
        return math.fsum(
            self._idf[t] * f.counts[t] * (k1 + 1) / (f.counts[t] + length_penalty)
            for t in terms
            if t in f.counts
        )

    def _allowed(self, chunk: Hit, query: str) -> bool:
        # 演练用的冲突样本不应混入真实课题，必须显式提及虚构对象。
        if not chunk.synthetic:
            return True
        keys = self._by_id[chunk.doc_id].keywords
        return bool(keys and keys[0] and normalize(keys[0]) in query)

    def _rerank(self, i: int, query: str, terms: set[str], fusion: float, cosine: float) -> float:
        """覆盖率区分正文与标题，RRF 归一到双路均排第一时的理论上界。"""
        f, chunk = self._features[i], self.chunks[i]
        total = math.fsum(self._idf.get(t, 0) for t in terms)
        covered = math.fsum(
            self._idf[t] * (1 if t in f.body else 0.45) for t in terms if t in f.counts
        )
        coverage = covered / total if total else 0
        text = normalize(chunk.text)
        keywords = self._by_id[chunk.doc_id].keywords
        exact = query in text or any(
            (word := normalize(key)) in query and word in text for key in keywords if key
        )
        relevance = 0.25 * fusion * 61 / 2 + 0.27 * cosine + 0.35 * coverage + 0.13 * exact
        return relevance * (0.90 + 0.10 * chunk.authority)

    def search(self, query: str, top_k: int = 5, mode: str = "hybrid") -> list[Hit]:
        """四种模式复用同一批候选和分数。返回副本，外部改动不会污染索引。"""
        if mode not in {"bm25", "vector", "rrf", "hybrid"}:
            raise ValueError("mode 须为 bm25、vector、rrf 或 hybrid")
        query = normalize(query).strip()
        if not query or top_k <= 0:
            return []
        counts = Counter(tokenize(query))
        terms = set(counts)
        aliases = concepts(query, terms)
        vector = self._vectors.project(counts, aliases)
        scores: dict[str, dict[int, float]] = {"bm25": {}, "vector": {}}
        for i, chunk in enumerate(self.chunks):
            if not self._allowed(chunk, query):
                continue
            if sparse := self._bm25(self._features[i], terms):
                scores["bm25"][i] = sparse
            if dense := self._vectors.cosine(i, vector):
                scores["vector"][i] = dense

        ranks = {
            name: {
                idx: rank for rank, idx in enumerate(sorted(route, key=route.get, reverse=True), 1)
            }
            for name, route in scores.items()
        }
        scores["rrf"] = rrf(ranks.values())
        if mode == "hybrid":
            scores["hybrid"] = {
                i: self._rerank(i, query, terms, fused, scores["vector"].get(i, 0.0))
                for i, fused in scores["rrf"].items()
            }

        route = scores[mode]
        hits = []
        for i in sorted(route, key=route.get, reverse=True)[:top_k]:
            f = self._features[i]
            hits.append(
                self.chunks[i].model_copy(
                    deep=True,
                    update={
                        "score": route[i],
                        "bm25": scores["bm25"].get(i, 0.0),
                        "vector": scores["vector"].get(i, 0.0),
                        "rrf": scores["rrf"][i],
                        "ranks": {key: rank[i] for key, rank in ranks.items() if i in rank},
                        "matched_terms": sorted((terms & f.counts.keys()) | (aliases & f.aliases)),
                    },
                )
            )
        return hits
