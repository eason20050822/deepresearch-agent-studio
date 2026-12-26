"""对历史 Observation 做有界的抽取式摘要，原始证据由 Session 独立保管。"""

from __future__ import annotations

import json
import re

from backend.llm import estimate_tokens
from backend.models import Hit

_Row = dict[str, str | bool]


def _tokens(value: object) -> int:
    # 与 LLMClient 的 JSON 序列化口径一致，字段名、转义符和标点也消耗上下文。
    return estimate_tokens(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _excerpt(text: str, limit: int = 64) -> str:
    """优先摘录第一条带数字的原句，保留小数点和单位，不另行生成结论。"""
    first = ""
    for match in re.finditer(r"[^。！？!?\n]+[。！？!?]?", text):
        sentence = match[0].strip()
        first = first or sentence
        if number := re.search(r"\d", sentence):
            start = max(0, min(number.start() - 16, len(sentence) - limit))
            end = start + limit
            return (
                ("…" if start else "") + sentence[start:end] + ("…" if end < len(sentence) else "")
            )
    return (first or text)[:limit] + ("…" if len(first or text) > limit else "")


class ContextWindow:
    """只限制观察历史的预算，单次推理的系统提示和输出另行计量。"""

    def __init__(self, budget: int):
        if budget < 1:
            raise ValueError("观察窗口至少需要 1 token")
        self.budget = budget
        self.compressions = 0
        self._rows: list[_Row] = []
        self._seen: set[str] = set()
        self.tokens = _tokens(self._rows)

    @property
    def retained_ids(self) -> list[str]:
        return [str(row["chunk_id"]) for row in self._rows]

    def render(self) -> list[_Row]:
        """返回独立快照，避免调用方修改历史或使 tokens 计数失效。"""
        return [row.copy() for row in self._rows]

    def add(self, hits: list[Hit]) -> None:
        previous = len(self._rows)
        for hit in hits:
            if hit.chunk_id not in self._seen:
                self._seen.add(hit.chunk_id)
                # 如果连编号都放不下，直接留在 Session 的证据表，避免挤掉已有内容。
                if _tokens([{"chunk_id": hit.chunk_id, "text": ""}]) > self.budget:
                    continue
                self._rows.append({"chunk_id": hit.chunk_id, "text": hit.text})
        if len(self._rows) == previous:
            return

        self.tokens = _tokens(self._rows)
        if self.tokens > self.budget:
            self._compress()
            self.tokens = _tokens(self._rows)
            self.compressions += 1

    def _compress(self) -> None:
        # 每行独立上取整，并为逗号和外层方括号留位，得到总开销的保守上界。
        # 这样只需线性扫描，不必每换一行摘要就重新序列化整个窗口。
        costs = [_tokens(row) + 1 for row in self._rows]
        total = sum(costs) + 1
        for i, row in enumerate(self._rows):
            if total <= self.budget:
                break
            if i == len(self._rows) - 1 and costs[i] + 1 <= self.budget:
                break  # 最新观察单独装得下时保留原文，先淘汰最旧摘要。
            if row.get("summary"):
                continue
            summary = {**row, "text": _excerpt(str(row["text"])), "summary": True}
            cost = _tokens(summary) + 1
            if cost < costs[i]:
                total -= costs[i] - cost
                costs[i] = cost
                self._rows[i] = summary

        # 摘要仍然超限时优先保留最近的证据。极长 ID 不裁剪，以免生成错误引用。
        retained = []
        remaining = self.budget - 1
        for row, cost in zip(reversed(self._rows), reversed(costs), strict=True):
            if cost <= remaining:
                retained.append(row)
                remaining -= cost
        self._rows = retained[::-1]
