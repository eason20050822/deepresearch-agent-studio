"""显式选择的 v3 研究路径。普通研究与历史协议仍使用原四角色引擎。"""

from __future__ import annotations

import re

from backend.claims.falsifier import Falsifier, draft_sentences
from backend.claims.graph import reconcile
from backend.core.critic import CriticAgent
from backend.core.engine import ResearchEngine
from backend.core.literature import check_paper_chain
from backend.core.researcher import ResearcherAgent
from backend.core.session import Session
from backend.core.writer import WriterAgent
from backend.models import Plan, Review
from backend.rag import HybridIndex
from backend.storage import Repository


def is_bibliographic(question: str) -> bool:
    return bool(re.search(r"论文编号|论文号|arxiv|书目", question, re.I))


class AuditedWriter(WriterAgent):
    async def write(self, session: Session, review: Review) -> None:
        # 真实模型仍然提交完整初稿。只有经二次拆句验真的终稿能进入 SSE 或记忆。
        await super().write(session, review)
        if not session.hunt:
            raise RuntimeError("缺少反证审查，禁止发布")
        run = session.run
        refs = {c.number: c.chunk_id for c in run.citations}
        final = reconcile(session.hunt, run.report, refs)
        run.report = final.report
        run.citations = final.citations
        run.outcome = final.outcome
        session.claim_graph = {**final.graph, "draft_refs": list(refs.values())}
        session.trace.emit("claim_graph", graph=session.claim_graph)


class GraphResearchEngine(ResearchEngine):
    def __init__(self, repository: Repository, index: HybridIndex):
        super().__init__(repository, index)
        self.researcher = ResearcherAgent(pin_refine=True)
        self.falsifier = Falsifier()
        self.writer = AuditedWriter()

    async def _review(self, session: Session) -> Review:
        if is_bibliographic(session.run.question):
            # 按题面选择已有的书目审核器。不要在可并发共享的 engine 上切换状态。
            return await self._review_with(session, CriticAgent(check_paper_chain))
        return await super()._review(session)

    async def _loop(self, session: Session, plan: Plan) -> Review:
        review = await super()._loop(session, plan)
        session.hunt = await self.falsifier.examine(session, draft_sentences(session, review))
        return review
