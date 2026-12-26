"""对明确限定条件做保守核对，防止把不同主体的证据拼成一个答案。

这是开放语料上的启发式门槛，不是一套通用的自然语言蕴含证明。宁可指出
缺少地区、指标或时间的同一口径观测，也不从两个独立的总体推出它们的交集。
"""

from __future__ import annotations

import re

from backend.core.intent import compact, normalize_periods
from backend.models import Document, Hit

# 保留可观察的限定词。资料发布于某年，不等于资料中的测量也发生在那一年。
_PLACE = re.compile(
    r"中国大陆|中国|欧洲|欧盟|美国|日本|韩国|加拿大|墨西哥|澳大利亚|德国|英国|法国|"
    r"巴西|挪威|泰国|新加坡|北美|南美|东南亚|印度|境内|海外|全球"
)
# 用户可能省略“年”。排除型号、长整数、小数和常见数量单位，如“2009.2 万个”。
_YEAR = re.compile(
    r"(?<![a-zA-Z0-9.])(?:19|20)\d{2}(?![\d.]|\s*(?:万|亿|元|美元|个|辆|台|次|颗|条|%|[GT]B))"
)
_PERIOD = re.compile(r"第[一二三四]季度|上半年|下半年|(?<!\d)(?:1[0-2]|[1-9])月")
_ACTUAL = re.compile(
    r"实际|实绩|已实现|最终统计|(?:不[接受容许能可使采用要]+|排除|拒绝).{0,5}(?:预测|预计|估算)"
)
_ESTIMATE = re.compile(r"预测|预计|预估|估计|估算|将达|有望")
_CONDITION = re.compile(r"室温|常温|高温|低温|零下|医疗|无人驾驶|空载|满载")
_ORGANIZATION = re.compile(r"([一-鿿]{2,8}(?:大学|医院|集团|银行|汽车|研究院|工厂|产业园))")
_PRICE = re.compile(r"电价|电费|售价|单价|均价|采购价|价格")
_QUANTITATIVE = re.compile(
    r"多少|多大|多高|多长|几[个台辆项种倍点]|率|销量|交付|价格|成本|产量|误差|带宽|用量|数量|能耗"
)
_GENERIC_ENDINGS = ("电动汽车", "新能源汽车", "纯电汽车", "混动汽车", "智能汽车", "乘用汽车")


def _names(question: str) -> list[str]:
    """识别明确点名的中文主体，排除通用类别和问句中的连接词。"""
    result = []
    for raw in _ORGANIZATION.findall(question):
        if raw.endswith(_GENERIC_ENDINGS) or re.search("多少|几辆|几台|几款", raw):
            continue
        name = re.split("请问|请查|查询|介绍|比较|对比|关于|年|和|与|的|在|是|由", raw)[-1]
        if len(name) >= 4:
            result.append(name)
    return result


def _hardware_gaps(question: str, hits: list[Hit], subjects: list[str]) -> list[str]:
    """型号、规格和单位须在同一句。内存容量和每秒传输的字节数不能混用。"""
    units = {}
    if re.search(r"(?:显存|HBM|内存)\s*(?:容量|大小|有多少|是多少)|多少显存", question, re.I):
        units["显存容量"] = r"\d\s*(?:GiB|GB|TB)(?!\s*/)"
    if re.search(r"(?:显存|HBM|内存)\s*带宽", question, re.I):
        units["内存带宽"] = r"\d\s*(?:GiB|GB|TB)\s*/s"
    if not units:
        return []
    measured = {m.subject for h in hits for m in h.measurements if m.subject}
    models = [
        term
        for term in subjects
        if term in measured
        or (
            re.fullmatch(r"[a-z][a-z0-9]*\d[a-z0-9]*", compact(term))
            and not re.match(r"HBM|FP|INT|BF", term, re.I)
        )
    ]
    sentences = [s for h in hits for s in re.split("[。！？]", h.text)]
    result = []
    for name in models:
        for metric, unit in units.items():
            if not any(
                compact(name) in compact(s)
                and re.search(unit, s, re.I)
                and re.search("显存|HBM|内存", s, re.I)
                for s in sentences
            ):
                result.append(f"{name} 的{metric}")
    return result


def _tags(text: str) -> tuple[list[str], list[str], list[str]]:
    normalized = normalize_periods(text)
    return _PLACE.findall(normalized), _YEAR.findall(normalized), _PERIOD.findall(normalized)


def _matches(text: str, scope: list[str]) -> bool:
    # 比较完整期间，不能把 12 月误判成 2 月。
    tags = {tag for group in _tags(text) for tag in group}
    return tags.issuperset(scope)


def focused_hits(
    question: str, hits: list[Hit], subjects: list[str], docs: dict[str, Document]
) -> list[Hit]:
    """缩小定量和具名问题的证据范围，避免摘要用旁支材料作答。原始观察仍保留。"""
    if _QUANTITATIVE.search(question):
        places, years, periods = _tags(question)
        # 单月、单季有明确的证据时，不把同一文献的全年数据并入该期的答案。
        if len(set(periods)) == 1 and len(set(years)) <= 1:
            scope = years + periods + (places if len(set(places)) == 1 else [])
            hits = [h for h in hits if _matches(h.text, scope)] or hits
    elif not re.search(r"[a-zA-Z]{2}", question):
        return hits
    if len(subjects) < 2 or re.search("独立来源|交叉验证|多份|多来源", question):
        return hits

    # 文档 A 仅覆盖“预训练”，文档 B 同时覆盖“预训练”和目标算法时，优先 B。
    # 两份材料覆盖相同角度或各有独占角度时都保留，不能靠命中词数单独决胜。
    coverage: dict[str, set[str]] = {}
    for hit in hits:
        doc = docs.get(hit.doc_id)
        keywords = doc.keywords if doc else []
        text = compact(hit.title + " " + hit.text)
        coverage.setdefault(hit.doc_id, set()).update(
            s for s in subjects if s in keywords or compact(s) in text
        )
    keep = {
        key
        for key, terms in coverage.items()
        if not any(terms < other for other in coverage.values())
    }
    return [h for h in hits if h.doc_id in keep]


def scope_gaps(
    question: str, hits: list[Hit], subjects: list[str], docs: dict[str, Document]
) -> list[str]:
    """定量问题要求主体、地区和报告期联合出现。不同来源仍可分别回答不同的子问题。"""
    names = _names(question)
    text = " ".join(h.text for h in hits)
    missing = [name for name in names if name not in text]
    missing.extend(_hardware_gaps(question, hits, subjects))
    for condition in _CONDITION.findall(question):
        if condition not in text:
            missing.append(condition)
    # 能耗与电费是两个指标，只有用电量无法给出价格。
    for price in _PRICE.findall(question):
        if price in {"电价", "电费"}:
            if price not in text:
                missing.append(price)
        elif not _PRICE.search(text):
            missing.append(price)
    if not _QUANTITATIVE.search(question):
        return missing

    # “错误率 / 失效率 / 满意率”等至少要出现相应指标。通用的“比率”不做硬匹配。
    for metric in re.findall(r"[一-鿿]{2}率", question):
        if not metric.endswith(("比率", "概率", "频率", "功率", "效率")) and metric not in text:
            missing.append(metric)

    places, years, periods = _tags(question)
    # 单一时间与区域的约束最明确。涉及多地、跨年时不做笛卡尔积式的错误要求。
    scope = []
    for parts in (places, years, periods):
        if len(set(parts)) == 1:
            scope.append(parts[0])
    if not scope:
        return list(dict.fromkeys(missing))

    scoped = [h for h in hits if _matches(h.text, scope)]
    if scoped and _ACTUAL.search(question):
        scoped = [h for h in scoped if not _ESTIMATE.search(h.text)]
        if not scoped:
            return [*missing, " · ".join([*scope, "实际统计"])]
    if not scoped:
        missing.append(" · ".join(scope))
    else:
        # 文章首关键词通常是机构或产品名。只有它明确作为主体出现且有独立来源时
        # 才要求同段含有该主体，防止将 A 企业的全球数字套在 B 地区的行业总量上。
        primary = {doc.keywords[0] for doc in docs.values() if doc.keywords}
        for name in subjects:
            if name in primary and name not in places and name not in periods:
                if any(compact(name) in compact(h.text) for h in hits) and not any(
                    compact(name) in compact(h.text) for h in scoped
                ):
                    missing.append(f"{name} · {' · '.join(scope)}")
    return list(dict.fromkeys(missing))
