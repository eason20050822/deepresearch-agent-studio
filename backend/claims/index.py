"""从可见证据卡构建研究索引。先由同一解析器抽取测量，再交给检索器。"""

from backend.claims.atoms import atomize
from backend.models import Document, Measurement
from backend.rag import HybridIndex


def make_index(documents: list[Document]) -> HybridIndex:
    """给三组检索系统完全相同的可见语料。v2 原先的同口径冲突检测也能工作。"""
    enriched = []
    for doc in documents:
        if doc.measurements or doc.synthetic:
            raise ValueError("不接受手填测量标签或合成材料")
        observations = []
        for i, paragraph in enumerate(doc.paragraphs, 1):
            for reading in atomize(paragraph):
                item = reading.atom
                if item.book or not item.unit:
                    continue
                observations.append(
                    Measurement(
                        subject=item.subject,
                        metric=item.metric,
                        value=float(item.value.replace("−", "-")),
                        unit=item.unit,
                        scope=f"{item.period} · {item.scope}",
                        paragraph=i,
                    )
                )
        enriched.append(doc.model_copy(update={"measurements": observations}))
    return HybridIndex(enriched)
