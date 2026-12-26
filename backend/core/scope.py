"""对明确限定条件做保守核对，防止把不同主体的证据拼成一个答案。

这是开放语料上的启发式门槛，不是一套通用的自然语言蕴含证明。宁可指出
缺少地区、指标或时间的同一口径观测，也不从两个独立的总体推出它们的交集。
"""

from __future__ import annotations

import re

from backend.core.intent import compact
from backend.models import Document, Hit

# 保留可观察的限定词。资料发布于某年，不等于资料中的测量也发生在那一年。
_PLACE = re.compile(
    r"中国大陆|中国|欧洲|欧盟|美国|日本|韩国|加拿大|墨西哥|澳大利亚|德国|英国|法国|"
    r"巴西|挪威|泰国|新加坡|北美|南美|东南亚|印度|境内|海外|全球"
)
_YEAR = re.compile(r"20\d{2}(?=\s*年)")
_PERIOD = re.compile(r"第[一二三四]季度|上半年|下半年")
_CONDITION = re.compile(r"室温|常温|高温|低温|零下|医疗|无人驾驶|空载|满载")
_ORGANIZATION = re.compile(r"([一-鿿]{2,8}(?:大学|医院|集团|银行|汽车|研究院|工厂|产业园))")
_PRICE = re.compile(r"电价|电费|售价|单价|均价|采购价|价格")
_QUANTITATIVE = re.compile(
    r"多少|几[个台辆项种倍点]|率|销量|交付|价格|成本|产量|误差|带宽|用量|数量|能耗"
)
_GENERIC_ENDINGS = ("电动汽车", "新能源汽车", "纯电汽车", "混动汽车", "智能汽车", "乘用汽车")


def _names(question: str) -> list[str]:
    """识别明确点名的中文主体，排除通用类别和问句中的连接词。"""
    result = []
    for raw in _ORGANIZATION.findall(question):
        if raw.endswith(_GENERIC_ENDINGS):
            continue
        name = re.split("请问|请查|查询|介绍|比较|对比|关于|年|和|与|的|在|是|由", raw)[-1]
        if len(name) >= 4:
            result.append(name)
    return result


def scope_gaps(
    question: str, hits: list[Hit], subjects: list[str], docs: dict[str, Document]
) -> list[str]:
    """定量问题要求主体、地区和报告期联合出现。不同来源仍可分别回答不同的子问题。"""
    names = _names(question)
    text = " ".join(h.text for h in hits)
    missing = [name for name in names if name not in text]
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

    places, years, periods = (
        _PLACE.findall(question),
        _YEAR.findall(question),
        _PERIOD.findall(question),
    )
    # 单一时间与区域的约束最明确。涉及多地、跨年时不做笛卡尔积式的错误要求。
    scope = []
    for parts in (places, years, periods):
        if len(set(parts)) == 1:
            scope.append(parts[0])
    if not scope:
        return list(dict.fromkeys(missing))

    def in_scope(hit: Hit) -> bool:
        return all(part in hit.text for part in scope)

    scoped = [h for h in hits if in_scope(h)]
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
