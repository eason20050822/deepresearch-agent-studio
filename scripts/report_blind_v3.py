"""盲测已封存，仅读取归档排版表格。全文解析和统计在冻结的重放器中完成。"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from backend.eval.real_eval import digest
from backend.eval.v3.archive import RESULT, load_case
from backend.eval.v3.data import ARMS, DATA, ROOT
from scripts.blind_visibility import by_reference, passage_rates
from scripts.freeze_v3 import input_hashes, verify_code

DOCS = ROOT / "docs"
REPO = "https://github.com/eason20050822/deepresearch-agent-studio"
DEMO = "https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind"
ARCHIVE = "../backend/eval/blind_v3"
FAMILIES = {
    "bibliography": "书目追溯",
    "update": "年份更新",
    "scope": "分母与口径",
    "exception": "例外及拒答",
}
METRICS = {
    "accuracy": "任务准确率",
    "hallucination": "幻觉风险率",
    "false_positive": "拒答假阳性率",
    "catch": "反证捕获率",
    "seen_before_hunt": "反证在原观察中",
    "seen": "反证在最终观察中",
    "new_catch": "原观察外新捕获",
    "claim_precision": "声明有据率",
    "failure": "流程失败率",
    "coverage": "回答覆盖率",
    "tokens": "每题 Token",
    "latency_ms": "每题秒数",
}
PAIRS = ("C-B", "D-C", "B-A", "C-A", "D-A", "D-B", "D-S", "D-R")


def read(file: str):
    return json.loads((DATA / file).read_bytes())


def table(header: list[str], rows: list[list]) -> str:
    def row(cells: list) -> str:
        if len(header) != len(cells):
            raise ValueError(f"表头列数不符 {header}")
        return "| " + " | ".join(str(c).replace("|", r"\|") for c in cells) + " |"

    return "\n".join([row(header), row(["---"] * len(header)), *map(row, rows)])


def check_source_bytes(folder: Path) -> None:
    """不联网，不依赖文件名，校验自备的一手材料字节。动态网页可能已被修订。"""
    required = Counter(s["source_sha256"] for s in read("sources.json"))
    skipped = required.pop("", 0)
    if not folder.is_dir():
        raise FileNotFoundError(folder)
    available = {
        hashlib.sha256(f.read_bytes()).hexdigest()
        for f in folder.iterdir()
        if f.is_file() and not f.is_symlink()
    }
    missing = sorted(required.keys() - available)
    if missing:
        raise ValueError(f"未找到 {len(missing)} 个来源指纹 {missing}")
    print(
        f"Verified {len(required)} source digests for {sum(required.values())} cards. "
        f"{skipped} cards have no recorded byte digest."
    )


def supplement_note(pdf: Path | None = None) -> str:
    record = json.loads((DOCS / "BLIND_V3_SUPPLEMENT.json").read_bytes())
    if pdf is not None:
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("事后核对的 ITU 报告 PDF 指纹不符")
        print("Verified post-hoc ITU PDF separately from the sealed input files.")
    return f"""## 测完后对两张卡做的补充核对

{record["accessed"]}（北京时间），另查 [{record["publication"]}](<{record["url"]}>)。{record["locator"]}，城市 83%、农村 48%，分别与 C17、C38 相符。两个比例的分母分别是全球城市居民和全球农村居民。

该 PDF 与原网页同属 ITU，不能作为第二家独立来源。它没有进入检索、提示词或判分。原网页的两项空指纹保持原样。[补充记录](BLIND_V3_SUPPLEMENT.json)仅保存定位与 PDF 文件 SHA-256。

`{record["sha256"]}`

用 `python -m scripts.report_blind_v3 --check --itu-pdf 文件路径` 可单独比对这个文件。"""


def sources() -> str:
    docs = read("corpus.json")
    metadata = {s["document"]: s for s in read("sources.json")}
    refs = {c["url"].split("#")[0] for c in docs}
    pinned = {s["source_sha256"] for s in metadata.values() if s["source_sha256"]}
    unpinned = sorted(uid for uid, s in metadata.items() if not s["source_sha256"])
    subject = {
        "bibliography": "代码仓书目",
        "finding": "论文中的定量记录",
        "statistics": "统计资料与模型卡",
    }
    sections = []
    for topic, name in subject.items():
        rows = []
        for d in sorted(docs, key=lambda c: (c["source"], c["published_at"], c["id"])):
            if d["topic"] != topic:
                continue
            c = metadata[d["id"]]
            label = d["id"].replace("card", "C")
            url = d["url"]
            source = f"[{d['source']}](<{url}>)"
            if url.startswith("https://github.com/"):
                raw = (
                    url.split("#")[0]
                    .replace("/blob/", "/")
                    .replace("github.com", "raw.githubusercontent.com")
                )
                source += f" · [原始文件](<{raw}>)"
            rows.append(
                [
                    label,
                    d["paragraphs"][0],
                    source + "<br>" + c["locator"],
                    f"`{c['anchor']}`",
                    f"`{c['source_sha256'][:10]}`" if c["source_sha256"] else "未留存",
                ]
            )
        sections.append(
            f"## {name} · {len(rows)} 张\n\n"
            + table(["编号", "检索卡片原句", "一手材料与位置", "定位词", "指纹前缀"], rows)
        )
    intro = f"""# 盲测资料核对表

[盲测报告](BLIND_V3_REPORT.md) · [检索卡片]({ARCHIVE}/corpus.json) · [定位与完整 SHA-256]({ARCHIVE}/sources.json) · [题目]({ARCHIVE}/questions.json) · [判分键]({ARCHIVE}/gold.json)

{len(docs)} 张卡片对应 {len(refs)} 份一手材料（同一 URL 的不同行号或页码合并）。每卡一段。页面中的“原句”指卡片中的句子，它由原表或摘要归一为中文，方便逐字段复核。回到原始文献时，请同时核对表头、单位、年份、版本和小数位。有些定位词跨列，搜索时可只用数字。

- 编号 C01 即 `card01`。语料的署名、发布日期和检索词见卡片 JSON。书目固定到提交和行号，论文固定到摘要版本。论文卡年份为对应版本的年份。
- {len(docs) - len(unpinned)} 张卡有来源字节指纹，共 {len(pinned)} 个不同 SHA-256。网页为采集到的响应正文，论文为摘要页，PDF 为整份文件，GitHub 为原始 Markdown。{"、".join(uid.replace("card", "C") for uid in unpinned)} 的国际电信联盟网页在封存时仅核对可见文字，未取得稳定的原始响应，指纹留空。
- 查阅日为 {", ".join(sorted({s["accessed"] for s in metadata.values()}))}，按北京时间记。网页会更新，同一内容也可能因动态标记改变指纹。核对自备快照时，可把文件放在同一目录运行 `python -m scripts.report_blind_v3 --sources-only --source-dir 目录`。该命令不下载文件，不判定语义。
- 受控资料库只收录这些记录。材料可能来自同一份公报，不能把一张表拆成两段就算两家来源。公开材料的查阅需要联网，原表、整篇论文与网页副本不随包分发。"""
    return "\n\n".join([intro, supplement_note(), *sections]) + "\n"


def fmt(value: float, key: str, delta: bool = False) -> str:
    if key == "latency_ms":
        value /= 1000
    elif key != "tokens":
        value *= 100
    prefix = "+" if delta and value > 0 else ""
    if key == "tokens":
        amount = Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        return f"{prefix}{amount:,.3f}"
    return f"{prefix}{value:,.2f}"


def interval(item: dict, key: str = "accuracy", *, delta: bool = False) -> str:
    if item["estimate"] is None:
        return "—"
    values = [fmt(item[k], key, delta) for k in ("estimate", "low", "high")]
    result = f"{values[0]} [{values[1]}, {values[2]}]"
    if not delta and key not in {"tokens", "latency_ms"}:
        result = f"{item['total']}/{item['count']}<br>" + result
    return result


def metric_table(groups: dict, *, delta: bool = False) -> str:
    names = list(groups)
    rows = []
    for key, label in METRICS.items():
        if key not in groups[names[0]]["metrics"]:
            continue
        rows.append(
            [label, *(interval(groups[n]["metrics"][key], key, delta=delta) for n in names)]
        )
    return table(["指标", *names], rows)


def robustness(summary: dict) -> str:
    rows = []
    for metric, label in METRICS.items():
        data = [summary["arms"][a]["metrics"][metric] for a in ARMS]
        if all("wilson" in value for value in data):
            rows.append(
                [
                    label,
                    *(f"[{v['wilson'][0] * 100:.2f}, {v['wilson'][1] * 100:.2f}]" for v in data),
                ]
            )
    total = summary["bootstrap"]["draws"]
    exceptions = {}
    groups = {
        **summary["arms"],
        "S": summary["shadow"],
        "R": summary["repeat"],
        **summary["contrasts"],
    }
    for name, s in groups.items():
        for key, item in s["metrics"].items():
            draws = item["valid_draws"]
            if draws != total:
                exceptions.setdefault((key, draws), []).append(name)
    extra = "\n".join(
        f"- {METRICS[key]}在 {'、'.join(names)} 的有效抽样数为 {draws:,}/{total:,}。"
        for (key, draws), names in exceptions.items()
    )
    return (
        "全对、全错或差值恒等时，自举区间会退化。下表另给各组二元比例的 Wilson 95% 参考区间（%）。"
        "这些区间不替代配对检验，也不把同一题的数条声明视作独立样本。\n\n"
        + table(["指标", *ARMS], rows)
        + "\n\n零分母抽样按预注册剔除。除下列项目外，所有指标及差值均使用全部 5,000 次抽样。\n\n"
        + (extra or "没有零分母抽样。")
    )


def paired_results(summary: dict) -> str:
    def p(value: float) -> str:
        return f"{value:.6g}"

    rows = []
    for name in PAIRS:
        data = summary["contrasts"][name]
        counts = data["paired"]
        adj = counts.get("holm_p")
        verdict = "同稿诊断" if adj is None else "显著" if adj < 0.05 else "未达显著"
        rows.append(
            [
                f"**{name}**" if name in PAIRS[:2] else name,
                " / ".join(str(counts[k]) for k in ("wins", "losses", "ties")),
                interval(data["metrics"]["accuracy"], delta=True),
                p(counts["exact_p"]),
                p(adj) if adj is not None else "—",
                verdict,
            ]
        )
    return table(
        ["左减右", "胜 / 负 / 平", "准确率差（百分点）与 95% 区间", "精确 p", "Holm p", "判定"],
        rows,
    )


def costs(summary: dict) -> str:
    rows = []
    for arm in ARMS:
        record = summary["arms"][arm]
        t = record["totals"]
        rows.append(
            [
                arm,
                t["requests"],
                f"{t['prompt_tokens']:,} / {t['completion_tokens']:,}",
                f"{t['tokens']:,}",
                f"{t['blocks']} / {t['retries']}",
                f"{t['searches']} / {t['hunter_queries']}",
                f"{t['median_ms'] / 1000:.2f}",
                f"{record['metrics']['latency_ms']['total'] / 1000:,.2f}",
            ]
        )
    return table(
        [
            "组",
            "请求",
            "输入 / 输出",
            "总 Token",
            "拦截 / 重试",
            "检索 / 其中反证",
            "中位秒数",
            "累计秒数",
        ],
        rows,
    )


def state(trial: dict) -> str:
    if trial["failed"]:
        return "停"
    if trial["score"]["passed"]:
        return "✓"
    return "险" if trial["score"]["hallucination"] else "缺"


def cases(rows: list[dict], raw: dict) -> str:
    cases = []
    for r in rows:
        uid = r["id"]
        d = r["arms"]["D"]
        graph = raw[uid]["arms"]["D"]["graph"]
        note = d["score"]["reason"] or "通过"
        if graph and not d["failed"]:
            c = graph["cut"]
            if c["obligations"]:
                note += f"<br>最少 {c['size']} 段，单源 {len(c['fragile'])} 条"
        cases.append(
            [
                f"[{uid}]({DEMO}&case={uid}) · [原档]({ARCHIVE}/raw/{uid}.json)",
                FAMILIES[r["family"]],
                "".join(r["order"]),
                *(state(r["arms"][a]) for a in ARMS),
                state(r["shadow"]),
                state(r["repeat"]),
                note,
            ]
        )
    return table(["题号", "类型", "次序", *ARMS, "S", "R", "D 的判定"], cases)


def bridge_table(rows: list[dict]) -> str:
    def step(t: dict) -> str:
        target = set(t["score"]["facts"][1]["matching_chunks"])
        for e in t["searches"]:
            if not e["ok"] or not target.intersection(e["hits"]):
                continue
            if e["agent"] == "Falsifier":
                return "反证"
            return "补查" if e["round"] else "首轮"
        return "未见"

    data = []
    for r in rows:
        if r["family"] == "bibliography":
            data.append(
                [
                    r["id"],
                    *(step(r["arms"][a]) for a in "BCD"),
                    *(len(r["arms"][a]["host_queries"]) for a in "CD"),
                ]
            )
    return table(["题号", "B 首见", "C 首见", "D 首见", "C 直发数", "D 直发数"], data)


def audit_paths(raw: dict) -> str:
    """仅做描述性一致性检查，不能据此选择样本或改变评分。"""

    def signature(t: dict, *, answer: bool = False) -> Counter:
        # 不要求并行分支同序。不比较响应 ID、时钟、服务端速率等逐次变化的量。
        return Counter(
            digest(
                [
                    c["role"],
                    c["attempt"],
                    c["request"],
                    c["response"]["choices"][0]["message"]["content"] if answer else None,
                ]
            )
            for c in t["calls"]
        )

    def first_pool(t: dict) -> set[str]:
        return {
            h
            for q in t["searches"]
            if q["ok"] and not q["round"] and q["agent"] != "Falsifier"
            for h in q["hits"]
        }

    pairs = [r["arms"] for r in raw.values()]
    bc = sum(first_pool(p["B"]) == first_pool(p["C"]) for p in pairs)
    cd = sum(signature(p["C"]) == signature(p["D"]) for p in pairs)
    texts = sum(signature(p["C"], answer=True) == signature(p["D"], answer=True) for p in pairs)
    drafts = sum(
        p["D"]["graph"] is not None and p["D"]["graph"]["draft"] == p["C"]["report"] for p in pairs
    )
    counts = []
    for a in ARMS:
        trials = [p[a] for p in pairs]
        blocks = Counter()
        for t in trials:
            blocks.update(t["block_types"])
        counts.append(
            [
                a,
                sum(bool(t["refinements"]) for t in trials),
                sum(len(t["host_queries"]) for t in trials),
                sum(t["fences"] for t in trials),
                sum(t["format_retries"] for t in trials),
                "、".join(f"`{k}` {v}" for k, v in sorted(blocks.items())) or "—",
            ]
        )
    return f"""### 同一题上的模型输入真的一样吗？

以下为事后描述检查，不改变任何任务的计分。B 与 C 首轮成功回包的段落集合相同 {bc}/24 题。C 与 D 的完整请求相同 {cd}/24 题，连模型输出正文也逐次相同 {texts}/24 题。能在 D 图中找到与 C 报告逐字相同初稿的有 {drafts}/24 题，缺失图谱不能算相同。

比较按角色、尝试次数、完整请求组成的多重集做配对，允许并发分支到达顺序不同。比较输出时再加上响应正文，不比较响应 ID 或时钟。相同的输入输出仍是两次独立调用，每次的用量与耗时分别入账。

{table(["组", "发生补查的题数", "宿主直发数", "去围栏", "格式重试", "拦截类别及次数"], counts)}

一次输出可能触发多项校验。去围栏是格式修正，拦截数、请求数与任务失败数的分母各不相同。"""


def first_observation(trial: dict, fact: dict) -> tuple[str, str]:
    """以封存判分匹配到的段落为准。并发分支按审计记录的顺序定位。"""
    for i, search in enumerate(trial["searches"], 1):
        if not search["ok"]:
            continue
        for rank, hit in enumerate(search["hits"], 1):
            if hit in fact["matching_chunks"]:
                card = hit.split(":")[0].replace("card", "C")
                stage = "补查" if search.get("round") else "首轮"
                if search["agent"] == "Falsifier":
                    stage = "反查"
                return stage, f"{stage} #{i} · {card} 第 {rank} 位"
    return "未见", "未见"


def origins(rows: list[dict]) -> str:
    records = []
    for arm in "BCD":
        stages: Counter = Counter()
        for row in rows:
            trial = row["arms"][arm]
            for fact in trial["score"]["facts"]:
                stage, _ = first_observation(trial, fact)
                if fact["seen"] != (stage != "未见"):
                    raise ValueError("无法从回包定位标注事实")
                stages[stage, "all"] += 1
                stages[stage, "counter"] += int(fact["counter"])
        records.append(
            [
                arm,
                *[
                    f"{stages[s, 'all']}（{stages[s, 'counter']}）"
                    for s in ("首轮", "补查", "反查", "未见")
                ],
            ]
        )
    return table(["实测组", "首轮首见", "补查首见", "反查首见", "未见"], records)


def visibility(data: dict, raw: dict) -> str:
    cards = {c["id"]: c for c in read("corpus.json")}
    indices = {
        uid: {arm: by_reference(t, cards) for arm, t in r["arms"].items()} for uid, r in raw.items()
    }
    rates = passage_rates(data["cases"], indices)
    labels = {
        "observations": "Researcher 观察中有原句",
        "chosen": "Researcher 选择片段",
        "history": "Critic 历史中有原句",
        "claims": "Critic 候选中有原句",
        "evidence": "发给 Writer 的原句",
        "order": "Writer 有效排序含该段",
        "prose": "Writer 通过校验的摘要或结论引用该段",
        "cited": "宿主交付的主结论命中且有据",
    }
    for arm in ARMS:
        if rates[arm]["cited"] != data["summary"]["arms"][arm]["metrics"]["catch"]:
            raise ValueError("反证交付区间与冻结结果不一致")
    rows = [[label, *(interval(rates[a][key]) for a in ARMS)] for key, label in labels.items()]
    recovered = [
        f"[{case['id']}]({DEMO}&case={case['id']})"
        for case in data["cases"]
        for fact in case["arms"]["D"]["score"]["facts"]
        if fact["counter"]
        and fact["expressed"]
        and fact["cited"]
        and not any(
            indices[case["id"]]["D"]["refs"].get(ref, {}).get("evidence")
            for ref in fact["matching_chunks"]
        )
    ]
    return f"""### 模型收到过这条反证吗？

**事后路径核对。** 将成功检索的片段编号和完整卡片原句同时匹配到模型输入，再查校验器保留的选择、排序和引用。一个事实沿同一行只计一次。仍按题分层抽 5,000 次给出 95% 区间。A 闭卷，没有材料输入。末行沿用冻结的反证捕获率，其他行只描述片段经过的位置，不改变判分，也不做额外显著性检验。

{table(["反证所在的字段", *ARMS], rows)}

这几行不一定逐行递减。Critic 同时收到检索历史和研究员提名。宿主可用已核实原句重建被拦下的摘要，也可直接利用先前的工具观察。进入输入只能证明模型收到这段文字，无法证明它理解或采用了该事实。

D 组有 {len(recovered)} 条反证在 Writer 输入中缺席，最后进入了主结论，见{"、".join(recovered)}。以 [V01 第 9 次调用]({DEMO}&case=V01&view=calls&arm=D&call=9)为例，Writer 只收到 585 GW。2025 年的 692 GW 已在[第 4 次调用]({DEMO}&case=V01&view=calls&arm=D&call=4)的观察里，宿主在写作后按观测期改写。可从图下的“模型收到过这段吗”打开任一原始请求。"""


def movement(data: dict, raw: dict) -> str:
    rows = data["cases"]
    summary = data["summary"]
    trials = [case["arms"]["D"] for case in raw.values()]
    graphs = [t["graph"] for t in trials if t["graph"] and not t["failed"]]
    labels = Counter(s["label"] for g in graphs for s in g["sentences"])
    edges = Counter(e["relation"] for g in graphs for e in g["edges"])
    essential = sum(len(g["cut"]["essential"]) for g in graphs)
    fragile = sum(len(g["cut"]["fragile"]) for g in graphs)
    supported = sum(len(g["cut"]["obligations"]) for g in graphs)
    selected = sum(g["cut"]["size"] for g in graphs)
    redundant = sum(len(g["cut"]["redundant"]) for g in graphs)
    novel = sum(
        any(not p["initial"] and p["id"] in g["cut"]["selected"] for p in g["evidence"])
        for g in graphs
    )
    s = summary["arms"]["D"]["metrics"]
    observations = s["seen_before_hunt"]["total"]
    seen = s["seen"]["total"]
    counter = s["catch"]["total"]
    new = s["new_catch"]["total"]
    total = s["catch"]["count"]
    result = []
    for r in rows:
        a = r["arms"]["D"]
        for i, fact in enumerate(a["score"]["facts"]):
            if not fact["counter"]:
                continue
            states = []
            for t in (r["arms"]["C"], r["shadow"], r["repeat"], a):
                f = t["score"]["facts"][i]
                if f["expressed"] and f["cited"]:
                    status = "交付"
                elif t["failed"]:
                    status = "停"
                elif f["expressed"]:
                    status = "缺引"
                elif f["anywhere"]:
                    status = "仅正文"
                else:
                    status = "未写" if f["seen"] else "未见"
                states.append(status)
            result.append(
                [
                    f"[{r['id']}]({DEMO}&case={r['id']})",
                    fact["label"],
                    first_observation(a, fact)[1],
                    *states,
                ]
            )

    def counts(values: Counter, keys: tuple[str, ...]) -> str:
        return "、".join(f"`{k}` {values[k]}" for k in keys)

    return f"""## 反证究竟从哪里来？

D 的 {total} 项反证机会中，研究者已见 **{observations}** 项，Falsifier 又找到 **{seen - observations}** 项。最终主结论写出且正确引用了 **{counter}** 项。其中原观察外新增并交付 **{new}** 项。把全部 {counter} 项都记到新增检索头上会混入原观察的贡献。

下表按首次成功返回匹配段落的阶段统计必要事实，括号里是其中的预标反证。各组分别核对，同一题内的多项事实在抽样时一起移动。[逐条交互核对]({DEMO}&view=pairs&metric=catch)

{origins(rows)}

下面一行是一条反证事实。# 为 D 组工具记录序号，排名从 1 开始。[工具档案](../backend/eval/v3/trial.py)按是否反查、轮次、查询词和模式排序。同一阶段命中多次时列出档案里第一处。序号不能还原并发任务的返回时刻。“缺引”指主答案提到事实却没有有效引文。“仅正文”表示报告提及、主答案遗漏。“未写”指工具找到了，正文里没有。“停”指任务未成功交付。

{table(["题号", "预标事实", "D 首次可见", "C", "S", "R", "D"], result)}

{visibility(data, raw)}

### 发布出去的每句话靠什么支撑？

- D 有 {len(graphs)} 个成功交付且附图的报告。终稿标签按句统计，{counts(labels, ("VERIFIED", "CONTESTED", "SCOPE_LIMITED", "INSUFFICIENT"))}。
- 终稿连边按声明与原段读数计，{counts(edges, ("SUPPORTS", "CONTRADICTS", "SCOPE_MISMATCH", "OUTDATED"))}。同段可以支撑多项结论，边数不等于独立来源数。
- {supported} 项可发布声明中，{fragile} 项只有一组来源。各题的支持段落分别求最小覆盖，合计选中 {selected} 段，另有 {redundant} 段不必选，{essential} 段一旦移除就有声明失去支持。{novel} 题实际采用了原观察外的材料。这里只统计成功交付的图，失败仍在准确率分母中。

单源按署名或域名合并。一个机构的统计公报也可能是该数字最合适的出处。该标记提醒复核单点依赖，不能直接当作错误。图中“已核验”只代表声明有匹配证据，回答是否切题要另查封存的判分键。

### 书目题真的要走到第二跳吗？

每组用第一次命中目标摘要的**成功工具回包**分类。“首轮”包括首次规划下的所有研究查询。即使流程随后失败，实际取回的材料也保留。A 闭卷没有观察。直发数只统计 Critic 补查，反证轮另计。

{bridge_table(rows)}

这里按实际命中阶段记录偶然首轮命中。旧 [12 题机制消融](HOP_ABLATION.md)另有词面隔离约束，本轮未按召回难度筛题。"""


def audit_batch(data: dict) -> str:
    lineage = data["lineage"]
    server = data["server"]
    lease = data["lease"]
    seconds = (
        datetime.fromisoformat(data["finished_at"]) - datetime.fromisoformat(data["started_at"])
    ).total_seconds()
    return f"""## 运行收据与复核

1. [冻结标签]({REPO}/tree/{lineage["tag"]}) 指向 [`{lineage["freeze"][:12]}`]({REPO}/commit/{lineage["freeze"]})。此时没有正式题目。冻结范围见 [文件清单](../backend/eval/v3_freeze.json)。
2. [`{lineage["seal"][:12]}`]({REPO}/commit/{lineage["seal"]}) 单独封存题面、语料、来源和判分键。模型只接收问题与协议允许的材料。所有四组执行顺序覆盖 A/B/C/D 的 24 种排列，各一次。
3. 从 `{data["started_at"]}` 到 `{data["finished_at"]}`，共 {data["tasks"]} 个任务、{data["requests"]:,} 次服务端请求。采集跨度 {seconds:,.2f} 秒，含任务间开销。排队 {lease["wait_ms"] / 1000:,.2f} 秒另计。锁每 {lease["poll_seconds"]} 秒检查一次，`{lease["released"]}` 释放。
4. {server["platform"]}，{server["device"]}。`{server["version"].splitlines()[0]}`。服务以 `{server["shutdown"]}` 关闭，退出码 {server["exit_code"]}，进程与端口退出检查通过。原始计数包含格式重试和失败。并发分支会互相等待，不能把各请求时长之和当作任务墙钟时间。

| 核对项 | SHA-256 |
| --- | --- |
| {data["model"]["alias"]} | `{data["model"]["sha256"]}` |
| llama-server | `{server["sha256"]}` |
| 冻结清单 | `{lineage["manifest"]}` |
| 逐题计分记录 | `{data["records_sha256"]}` |

### 不给答案文件，能复原报告吗？

可以做一次独立的[隔离回放](../scripts/check_blind_isolation.py)。从 Git 取冻结版后端与当时的排版依赖，保留旧回归去重用的本地资料。新题目录只放封存的 `questions.json` 和 `corpus.json`。执行进程没有新题答案键、来源定位表、回包文件或分数表。它使用隔离的 Python 导入路径，禁止建立外部连接。

另一个进程只从[首批归档提交]({REPO}/commit/8a6c5464fd63c9f833fab36f0a73c408a8e68fba)读取原始任务。收到题号、组别、角色与完整请求时核对原档，匹配后只给出这一条响应和原始单次耗时。每个响应恰好消费一次。最后核对全部动作、错误、工具、图、报告和计量的指纹。允许并发回包次序不同，回放的总时长不替代实测墙钟。

此项检查在盲测完成后添加。它检验公开输入与逐次回包是否足以重建 96 条路径和 {data["requests"]} 次请求，不能证明真实服务的身份、历史上从未有人看过题或材料未进入预训练。它不产生新的模型回答，也不参与判分。

在完整克隆中安装开发依赖后可只读复核。命令不会加载模型。使用没有 Git 历史的源码包时，跳过隔离回放，第一条改用 `--check`，并从常规重放命令删去 `--check-history`。这样只验证文件内部一致性。

```bash
python -m scripts.freeze_v3 --check-history
python -m scripts.run_blind_v3 --validate
python -m scripts.check_blind_isolation --check
python -m scripts.run_blind_v3 --check --check-history
python -m scripts.report_blind_v3 --check
python -m scripts.audit_bootstrap --check
python -m scripts.export_demo --check
```

如需独立复现，准备[同版二进制和权重](REAL_LLM_PROTOCOL.md)，运行 `python -m scripts.run_blind_v3 --run --output-root .local/repeat-v3`。可另传 `--server` 和 `--weights`。每个目标目录只允许一次采集，用相同的 `--output-root` 加 `--check --check-history` 复核。首批不接受覆盖。不同时期的系统负载与推理实现会影响数值和时延。"""


def report() -> str:
    data = read(RESULT)
    rows = data["cases"]
    raw = {row["id"]: load_case(DATA, row["id"]) for row in rows}
    if (
        data["lineage"]["manifest"] != verify_code()
        or data["lineage"]["inputs"] != input_hashes()
        or digest(rows) != data["records_sha256"]
        or any(digest(raw[r["id"]]) != r["raw_sha256"] for r in rows)
        or not data["server"]["stopped"]
        or len(raw) != 24
        or data["tasks"] != 96
    ):
        raise ValueError("冻结版本、批次完整性或归档校验失败")
    s = data["summary"]
    contrasts = s["contrasts"]
    scores = "，".join(f"{a} 组 {s['arms'][a]['metrics']['accuracy']['total']}/24" for a in ARMS)
    n = sum(len(g["facts"]) for g in read("gold.json"))
    paired = []
    for name, label in zip(PAIRS[:2], ("宿主直发补查", "增加声明图与反证检索"), strict=True):
        result = contrasts[name]
        obs = result["paired"]
        p = obs["holm_p"]
        test = "达到预注册显著性标准" if p < 0.05 else "未达预注册显著性标准"
        paired.append(
            f"- **{label}（{name}）**　准确率差 {interval(result['metrics']['accuracy'], delta=True)} "
            f"个百分点，{obs['wins']} 胜 {obs['losses']} 负 {obs['ties']} 平，Holm p = {p:.6g}，{test}。"
        )
    key_findings = "\n".join(paired)
    family = table(
        ["每类六题", *ARMS],
        [[label, *(interval(s["families"][k][a]) for a in ARMS)] for k, label in FAMILIES.items()],
    )
    extra = "\n\n".join(
        [
            f"### {title}\n\n" + metric_table({k: contrasts[k] for k in names}, delta=True)
            for title, names in [("另四组真实配对", PAIRS[2:6]), ("同稿差值", PAIRS[6:])]
        ]
    )
    return f"""# 冻结后，宿主直发和反证审校还有效吗？

[交互看板]({DEMO}&view=pairs) · [预注册协议](V3_PROTOCOL.md) · [88 张资料卡与出处](BLIND_V3_SOURCES.md) · [结果 JSON]({ARCHIVE}/results.json) · [原始回包]({ARCHIVE}/raw/) · [案例解读](REAL_LLM_REPORT.md)

**Qwen2.5-Coder 7B，24 道新题，四组各跑一次。** {scores}。连续校验失败也保留。方括号标出按题配对、分层自举 5,000 次的 95% 百分位区间。

{key_findings}

这里的盲测指**代码、提示词、裁决、指标和抽样办法先冻结，再制作新题**。开发者也参与制题，没有外部保管人。公开文献可能出现在预训练材料中。上次 4/12 到 11/12 是同题诊断，两批题不能合并。

## 对照与计分

| 组别 | 能看到什么 | 和相邻组的差异 |
| --- | --- | --- |
| A 单轮闭卷 | 题面 | 一次真实生成，无工具。内容答对可得分。 |
| B 既有研究流程 | 题面、共用的 88 段资料库 | 规划、研究、核查、写作。研究员须准确复述补查词。 |
| C 宿主直发 | 同 B | 仅将已确定的补查词交给宿主执行，依然由模型选段。 |
| D 直发与反证 | 同 C | 对提名声明发出三种反查，审校初稿，按证据缩小范围、并列争议或拒答。 |
| S 仅原观察 | 固定 D 初稿与原观察 | 仍用图上裁决，移除猎手新增的结果。 |
| R 重搜原题 | 同 S 并重复检索题面 | 和猎手次数、检索模式及 top-k 相同。 |

**只有 A 至 D 调用了模型。** C 和 D 分别推理，D−C 估计整套改动。S、R 是 D 初稿的离线复算，判断额外搜索是否比只重排现有证据或重复题面有效。R 的检索器是确定性的，只能排除机械重复，不能代表其他优质查询改写。

题集有 {n} 条必要事实，其中 {data["validated"]["counter_opportunities"]} 条为预标反证。应拒答 {data["validated"]["refusals"]} 题。每类六题。准确率要求主答案命中全部必要事实、行为正确且没有触发风险项。标注、判分和四个组之间的边界见[冻结实现](../backend/eval/v3/score.py)。

## 四组实测与 95% 区间

比例行上方为计数，下方为百分数。横线表示没有可计分母。每题成本含失败和重试，Token 取服务端实际输入与输出。耗时按主机墙钟统计。

{metric_table(s["arms"])}

- **声明有据率**（Claim Grounding Precision）按全文去重原子计算。拒答和失败可能没有断言。闭卷的无出处断言也进分母。
- **反证捕获率**（Falsification Catch Rate）要求主结论写出并正确引用预标事实。原观察指进入猎手之前的全部工具回包，包含 Critic 补查。新捕获一行的分母仍为全部预标反证。
- **幻觉风险**是规则代理，包括应拒仍答、误用预标诱导项或引入无支撑数字。错误拒答、漏答和未交付可能没有触发风险。结合回答覆盖率与失败率阅读。拒答假阳性只有三题，不能据此宣称系统可靠拒答。

{costs(s)}

{audit_paths(raw)}

### 预注册配对检验

比较方向为左减右。只对四个实测组的六个准确率差做双侧精确 McNemar 检验，统一 Holm 校正，阈值 0.05。粗体两行为主要问题。区间不做多重校正。即使区间不含零也不能绕过主判据。未达显著不能证明等效。

{paired_results(s)}

### 两个主要差值

比例差用百分点，消耗差分别用 Token 和秒。低风险、低失败率和低成本更好。

{metric_table({k: contrasts[k] for k in PAIRS[:2]}, delta=True)}

### 固定 D 初稿的两次复算

{metric_table({"S": s["shadow"], "R": s["repeat"]})}

<details>
<summary>查看另外四个实测对照、同稿差值、有效抽样次数和 Wilson 区间</summary>

{extra}

### 有限样本与分母

{robustness(s)}

如果想知道换一批重抽样会不会改变端点，可对照[完整重抽样分布](BOOTSTRAP_AUDIT.md)。这是事后数值复核，主报告继续按预注册的 5,000 次抽样展示。

</details>

## 分层准确率

{family}

每类只含六题。固定种子 `{s["bootstrap"]["seed"]}`，各类内部按题有放回抽六题，同一批题号同步作用于各组，重新计算分子、分母和差值。插值位置为 `(n−1)p`。这些区间反映题内抽样波动，无法覆盖多轮重新生成、设备差异、同源出版物的相关性及手工选题偏差。

{movement(data, raw)}

## 24 题逐项复核

✓ 表示通过，停表示流程失败，险表示触发风险代理，缺表示其余未通过。各题链接可展开实际检索、图谱、对照报告和逐次调用。只对 D 计算最小覆盖证书，统计在去重支持池内完成。

{cases(rows, raw)}

{audit_batch(data)}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sources-only", action="store_true")
    parser.add_argument("--source-dir", type=Path, help="可选的一手材料原始字节目录")
    parser.add_argument("--itu-pdf", type=Path, help="单独校验盲测结束后补核的 ITU 年报")
    args = parser.parse_args()
    if args.itu_pdf:
        supplement_note(args.itu_pdf)
    if args.source_dir:
        check_source_bytes(args.source_dir)
    files = {"BLIND_V3_SOURCES.md": sources()}
    if not args.sources_only:
        files["BLIND_V3_REPORT.md"] = report()
    for name, text in files.items():
        path = DOCS / name
        if args.check:
            if path.read_text(encoding="utf-8") != text:
                raise ValueError(f"文档与封存资料不一致 {name}")
            print(f"Verified {name}")
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"Wrote {name}")


if __name__ == "__main__":
    main()
