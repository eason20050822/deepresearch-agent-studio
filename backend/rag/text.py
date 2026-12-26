"""不依赖分词服务的双语切片、稀疏分词和向量特征。"""

import re
import unicodedata
from collections.abc import Iterator

_PARTS = re.compile(r"[一-鿿]+|[a-z0-9]+(?:\.[0-9]+)?")
STOP_WORDS = set(
    "如何 为什么 怎么 哪些 什么 多少 能否 是否 介绍 研究 请问 详细 分析 对比 比较 说明 相关 "
    "影响 情况 关于 有何 以及 一个 还有 可以 需要 可能 使用 什么样 报告 总结 结论 方面 "
    "the a an of what is are who when in and or to for compare with how why which does".split()
)
# 只有向量通道加入同义概念，便于直接观察 BM25 的词面限制。每组只增加一个维度。
CONCEPTS = (
    ("智能体", "agent", "agents"),
    ("大模型", "大语言模型", "llm", "llms"),
    ("并行", "并发", "parallel", "parallelization"),
    ("规划", "计划", "planning", "planner"),
    ("人工审批", "人在回路", "人类介入", "hitl", "human-in-the-loop"),
    ("上下文", "context"),
    ("检索增强生成", "rag", "retrieval-augmented"),
    ("稠密", "向量", "嵌入", "embedding", "embeddings", "dense", "vector"),
    ("关键词", "关键字", "keyword", "lexical"),
    ("混合检索", "混合搜索", "hybrid search"),
    ("重排", "重新排序", "rerank", "reranking", "reranker"),
    ("倒数排名融合", "倒数排序融合", "rrf", "reciprocal rank fusion"),
    ("分块", "切片", "切块", "chunk", "chunking"),
    ("推理", "inference"),
    ("显存", "vram"),
    ("吞吐", "throughput"),
    ("时延", "延迟", "latency"),
    ("电动汽车", "电动车", "新能源汽车", "ev", "evs", "electric vehicle"),
    ("纯电", "bev", "bevs"),
    ("插电混动", "插混", "phev", "phevs"),
    ("量子比特", "量子位", "qubit", "qubits"),
    ("纠错", "差错校正", "error correction"),
)


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


def tokenize(text: str) -> list[str]:
    """连续汉字滑动取二元组，拉丁字母与数字保留完整词，例如 BM25、H100。"""
    terms: list[str] = []
    for word in _PARTS.findall(normalize(text)):
        if "一" <= word[0] <= "鿿":
            terms.extend(word[i : i + 2] for i in range(len(word) - 1))
        else:
            terms.append(word)
    return [term for term in terms if term not in STOP_WORDS]


def concepts(text: str, terms: set[str]) -> set[str]:
    """英文缩写按完整词匹配，如不能把 retrieval 里的 ev 当成电动汽车。"""
    normalized = normalize(text)
    return {
        "~" + group[0]
        for group in CONCEPTS
        if any(
            alias in terms if alias.isascii() and alias.isalnum() else alias in normalized
            for alias in group
        )
    }


def split_paragraph(text: str, size: int = 220, overlap: int = 36) -> Iterator[str]:
    """尽量贴着句尾切分，保留前片末尾的原文，不跨段复制以免混淆出处。"""
    if size < 2 or not 0 <= overlap < size // 2:
        raise ValueError("分片长度至少为 2，重叠须非负且小于片长的一半")
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            # 只在后半段找断点，保证下一轮即使有重叠也一定前进。
            stops = list(re.finditer(r"[。！？；!?]|\.(?=\s)", text[start + size // 2 : end]))
            if stops:
                end = start + size // 2 + stops[-1].end()
        if part := text[start:end].strip():
            yield part
        if end == len(text):
            break
        start = end - overlap
