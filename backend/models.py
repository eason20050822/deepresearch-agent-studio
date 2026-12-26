"""运行时、评测和 HTTP 接口共用的边界契约。所有 ID 都是本次任务可追溯的值。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class State(str, Enum):
    IDLE = "IDLE"
    PLANNING = "PLANNING"
    RESEARCHING = "RESEARCHING"
    CRITIC_REVIEW = "CRITIC_REVIEW"
    REFINING = "REFINING"
    SYNTHESIZING = "SYNTHESIZING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Subtask(Contract):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    question: str = Field(min_length=2, max_length=400)
    priority: int = Field(default=2, ge=1, le=5)
    depends_on: list[str] = Field(default_factory=list, max_length=5)


class Plan(Contract):
    """初稿 3～6 项。允许人工审批时缩减为 1～2 项，仍需通过 DAG 校验。"""

    tasks: list[Subtask] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def validate_dependencies(self) -> Plan:
        graph = {t.id: set(t.depends_on) for t in self.tasks}
        if len(graph) != len(self.tasks):
            raise ValueError("子问题 ID 重复")
        if any(not deps.issubset(graph) for deps in graph.values()):
            raise ValueError("依赖的子问题不存在")
        if any(len(t.depends_on) != len(graph[t.id]) for t in self.tasks):
            raise ValueError("依赖项重复")
        done: set[str] = set()
        while len(done) < len(graph):
            ready = {key for key, deps in graph.items() if deps <= done} - done
            if not ready:
                raise ValueError("子问题依赖必须无环")
            done.update(ready)
        return self


class RunRequest(Contract):
    question: str = Field(min_length=2, max_length=320)
    mode: Literal["offline", "auto", "real"] = "auto"
    hitl: bool = False
    web: bool = False
    max_reflections: int = Field(default=2, ge=0, le=3)
    context_budget: int = Field(default=1800, ge=256, le=32000)
    # 一次请求的连接参数。快照只保存实际使用的模式，不序列化原请求。
    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=128)
    api_key: SecretStr | None = Field(default=None, exclude=True, repr=False, max_length=2048)


class Measurement(Contract):
    """只有指标、口径、单位一致时才比较数值，避免把不同市场的销量当作矛盾。"""

    subject: str = ""
    metric: str
    scope: str
    value: float = Field(allow_inf_nan=False)
    unit: str
    paragraph: int = Field(ge=1)


class Document(Contract):
    id: str
    topic: str
    title: str
    published_at: str
    authority: float = Field(ge=0, le=1)
    url: str
    source: str
    keywords: list[str]
    paragraphs: list[str] = Field(min_length=1)
    synthetic: bool = False
    measurements: list[Measurement] = Field(default_factory=list)


class Hit(Contract):
    """检索返回的证据片段。段落、分片从 1 编号。分数只在同一轮里比较。"""

    chunk_id: str
    doc_id: str
    title: str
    topic: str
    published_at: str
    authority: float = Field(ge=0, le=1)
    url: str
    source: str
    paragraph: int = Field(ge=1)
    text: str = Field(min_length=1)
    score: float = 0.0
    bm25: float = 0.0
    vector: float = 0.0
    rrf: float = 0.0
    ranks: dict[str, int] = Field(default_factory=dict)
    matched_terms: list[str] = Field(default_factory=list)
    synthetic: bool = False
    measurements: list[Measurement] = Field(default_factory=list)


class Claim(Contract):
    """Researcher 的候选论点始终携带证据，Critic 对原文重新校验。"""

    text: str = Field(min_length=1, max_length=1200)
    chunk_id: str
    task_id: str


class Feedback(Contract):
    issue: Literal["gap", "unsupported", "conflict", "tool_failure"]
    reason: str
    task_id: str = ""
    query: str = ""
    chunk_ids: list[str] = Field(default_factory=list)


class Review(Contract):
    accepted: list[Claim] = Field(default_factory=list)
    feedback: list[Feedback] = Field(default_factory=list)
    calculation_verified: bool = False

    @property
    def passed(self) -> bool:
        return (bool(self.accepted) or self.calculation_verified) and not self.feedback


class Citation(Hit):
    number: int = Field(ge=1)


class Usage(Contract):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    context_tokens: int = 0
    context_budget: int = 1800
    compressions: int = 0


class Run(Contract):
    trace_id: str = Field(default_factory=lambda: uuid4().hex)
    question: str
    mode: Literal["offline", "real"]
    state: State = State.IDLE
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)
    hitl: bool = False
    awaiting_approval: bool = False
    plan: Plan | None = None
    reflections: int = 0
    review: Review | None = None
    report: str = ""
    citations: list[Citation] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    outcome: Literal["answered", "partial", "abstained", "conflict", "failed"] | None = None
    error: str | None = None
    duration_ms: float = 0.0
