"""对 4 条声明、4 段原文的所有可覆盖关系，直接枚举选段验证冻结的证书。"""

from itertools import combinations, product

from backend.claims.cover import minimum_cover
from backend.models import Hit


def _passage(name: str, author: str, host: str, weight: float) -> Hit:
    return Hit(
        chunk_id=name,
        doc_id=name,
        title="覆盖练习",
        topic="虚构",
        source=author,
        url=f"https://{host}/{name}",
        authority=weight,
        paragraph=1,
        published_at="2026-01-01",
        text="仅检查证书，不参与推理。",
    )


def test_every_coverable_four_by_four_graph():
    # a、b 同署名，b、c 同站。只有支持池中也含 b 时，这两条线索才能把 a、c 归并。
    docs = {
        "a": _passage("a", "雪鹭", "m.example", 0.5),
        "b": _passage("b", "雪 鹭", "www.n.example", 0.9),
        "c": _passage("c", "翠鸟", "n.example", 0.9),
        "d": _passage("d", "山雀", "x.example", 0.8),
    }
    # 先少段，再按来源权重和编号破平。枚举顺序与实现的递归无关。
    subsets = [frozenset(s) for k in range(5) for s in combinations("bcda", k)]
    groups = {s: len(s) - ({"a", "b"} <= s) - ({"b", "c"} <= s) for s in subsets}
    for rows in product(subsets[1:], repeat=4):
        needs = {str(i): row for i, row in enumerate(rows)}
        feasible = [s for s in subsets if all(s & row for row in rows)]
        best = feasible[0]
        shortest = [s for s in feasible if len(s) == len(best)]
        cut = minimum_cover(needs, docs)
        assert cut["size"] == len(best)
        assert cut["selected"] == sorted(best)
        assert cut["redundant"] == sorted(frozenset.union(*rows) - best)
        assert cut["essential"] == sorted(frozenset.intersection(*feasible))
        assert cut["in_every_minimum"] == sorted(frozenset.intersection(*shortest))
        assert cut["fragile"] == [k for k, row in needs.items() if groups[row] == 1]
        for row, item in zip(rows, cut["obligations"], strict=True):
            assert item["selected"] == sorted(row & best)
            assert item["source_groups"] == groups[row]
