"""主报告只读本轮基准。附录分别从各实验档案取数，不合并样本或计量。"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

_TIERS = {"basic": "基础检索", "multi": "多跳对比", "adversarial": "对抗与故障"}
_NAMES = {"direct": "Direct", "react": "ReAct", "multi": "多智能体"}
_METRICS = (
    ("任务完成率", "completion", "passed", "total"),
    ("关键事实召回率", "recall", "fact_hits", "fact_total"),
    ("引用溯源准确率", "citation", "citations_valid", "citations_total"),
    ("幻觉拦截与拒答率", "guard", "guard_hits", "guard_total"),
    ("工具故障自愈率", "recovery", "recovery_hits", "recovery_total"),
)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    def row(values: list[str]) -> str:
        return "| " + " | ".join(v.replace("|", r"\|").replace("\n", " ") for v in values) + " |"

    return "\n".join(row(values) for values in (headers, ["---"] * len(headers), *rows))


def _summary(architectures: list[dict]) -> str:
    rows = []
    for name, key, numerator, denominator in _METRICS:
        row = [name]
        for arch in architectures:
            s = arch["summary"]
            row.append(
                f"{s[key]:.1%}（{s[numerator]}/{s[denominator]}）" if s[denominator] else "—"
            )
        rows.append(row)
    rows += [
        ["平均延迟（ms）", *(f"{a['summary']['latency_ms']:.2f}" for a in architectures)],
        ["每题估算 Token", *(f"{a['summary']['tokens']:,.1f}" for a in architectures)],
    ]
    return _table(["指标", *(a["name"] for a in architectures)], rows)


def _tiers(architectures: list[dict]) -> str:
    rows = []
    for tier, label in _TIERS.items():
        row = [label]
        for arch in architectures:
            cases = [c for c in arch["cases"] if c["tier"] == tier]
            passed = sum(c["passed"] for c in cases)
            detail = f"{passed}/{len(cases)}（{passed / len(cases):.0%}）" if cases else "—"
            row.append(detail)
        rows.append(row)
    return _table(["难度", *_NAMES.values()], rows)


def _status(case: dict) -> str:
    if not case["passed"]:
        return "未过 · " + case["category"]
    return {"abstain": "通过 · 拒答", "conflict": "通过 · 标明冲突"}.get(case["expected"], "通过")


def _comparison(cases: dict[str, dict[str, dict]]) -> str:
    """按题号对齐三种策略，随机打乱执行顺序也不会比较错位。"""
    changes = Counter(
        (cases["react"][key]["passed"], item["passed"]) for key, item in cases["multi"].items()
    )
    return (
        f"逐题比较 ReAct 和多智能体，两组均通过 {changes[True, True]} 题，"
        f"仅多智能体通过 {changes[False, True]} 题，仅 ReAct 通过 {changes[True, False]} 题，"
        f"均未通过 {changes[False, False]} 题。"
        "两组还存在检索次数和上下文用量差异，单凭这次对照无法把提升归因于某一个节点。"
    )


def _faults(cases: dict[str, dict[str, dict]]) -> str:
    def cell(case: dict) -> str:
        if case["recovered"] is None:
            return "—"
        status = "自愈" if case["recovered"] else "未自愈"
        degraded = f" · 降级 {case['degraded']} 次" if case.get("degraded") else ""
        return f"{status} · 重试 {case['retries']} 次{degraded}"

    rows = [
        [key, str(c["failures"]), *(cell(group[key]) for group in cases.values())]
        for key, c in cases["multi"].items()
        if c["failures"]
    ]
    return _table(["题号", "注入失败次数", *_NAMES.values()], rows)


def _remedy(case: dict, arch: str) -> str:
    """给出下一轮实验的可检验改动，保留闭卷基线的边界。"""
    if arch == "direct" and case["category"] == "事实缺失":
        if case["failures"]:
            return (
                "本题没有实际调用工具，故障注入不影响这次回答。保持闭卷基线不变，"
                "在检索组分别关闭和开启故障注入，比较是否仍能找回相同事实。"
            )
        return (
            "保留闭卷结果作对照。检索组应分别查找专名、计数和分类依据，"
            "只在正文覆盖全部所问细节后结束检索。"
        )
    if case["category"] == "拒答或冲突处理失败":
        if case["expected"] == "conflict":
            return (
                "按指标、范围和单位给记录分组。发现异值就保留两边的出处，追加独立复查。"
                "复测时同时检查报告能否列全数值并明确说明无法确认唯一结果。"
            )
        return (
            "把年限、命名实体和实验参数设成独立约束，逐项检查证据覆盖。"
            "把题中约束换成资料确有记载的值再测一次，防止一律拒答。"
        )
    if case["tier"] == "multi" and case["missed"]:
        return (
            "为每个比较对象单独保留候选名额，缺少一方时只补查该对象。"
            "保持候选总数不变，交换题目中的对象顺序，检查两组事实能否稳定复现。"
        )
    return case["fix"]


def _diagnosis(case: dict, arch: str, same_question: dict[str, dict]) -> str:
    """展示失败当次的可观察事实，避免把终稿缺失直接解释为检索失败。"""
    report = " ".join(
        line.strip()
        for line in case["report"].splitlines()
        if line.strip() and not line.startswith(("#", "|"))
    )
    fact_note = (
        f"命中 {case['fact_hits']}/{case['fact_total']} 条标注事实"
        if case["fact_total"]
        else "本题需明确拒答"
    )
    lines = [
        f"### {case['id']} · {_NAMES[arch]} · {case['category']}",
        case["question"],
        f"**失败证据**　{case['reason'].rstrip('。')}。本次调用工具 {case['tool_calls']} 次，"
        f"触发反思 {case['reflections']} 轮，{fact_note}。",
    ]
    if report:
        excerpt = report[:115] + ("…" if len(report) > 115 else "")
        lines.append(f"> 回答摘录　{excerpt}")
    anchors = dict.fromkeys(
        f"`{f['doc_id']}` 第 {f['paragraph']} 段"
        for f in case["facts"]
        if f["label"] in case["missed"]
    )
    if anchors:
        step = (
            "再对照检索返回、入选片段和终稿，区分召回失败与筛选遗漏。"
            if case["tool_calls"]
            else "这组闭卷策略没有检索步骤，无法主动补齐缺少的资料。"
        )
        lines.append("**核对原文**　先查 " + "、".join(anchors) + "。" + step)
    elif case["expected"] == "abstain":
        lines.append(
            "**核对范围**　核对主语、时间和实验条件。即使主题相近，也需要来源直接覆盖所问对象。"
        )
    elif case["expected"] == "conflict":
        lines.append("**核对口径**　指标、范围和单位一致却有两个值时，须列出双方记录并保留分歧。")
    comparison = next((key for key in reversed(_NAMES) if same_question[key]["passed"]), None)
    if comparison:
        other = same_question[comparison]
        # 优先指向包含缺失事实的具体段落，不一定是终稿的第一条引用。
        targets = {
            f"{f['doc_id']}:p{f['paragraph']}:"
            for f in case["facts"]
            if f["label"] in case["missed"]
        }
        matches = [s for s in other["sources"] if s.startswith(tuple(targets))]
        location = "、".join(f"`{source}`" for source in (matches or other["sources"])[:3])
        example = f"可核对其引用片段 {location}。" if location else "可复核其答复和终止条件。"
        lines.append(
            f"**同题对照**　{_NAMES[comparison]}通过本题，触发反思 {other['reflections']} 轮。{example}"
        )
    lines.append(f"**修复与回归**　{_remedy(case, arch)}")
    return "\n\n".join(lines)


def _bad_cases(cases: dict[str, dict[str, dict]]) -> str:
    counts = {
        key: Counter(c["category"] for c in group.values() if not c["passed"])
        for key, group in cases.items()
    }
    categories = sorted({name for totals in counts.values() for name in totals})
    if not categories:
        return "本轮未观察到失败。建议用未参与开发的语料和新问题进一步验证。"
    table = _table(
        ["首要失败类别", *_NAMES.values()],
        [[name, *(str(counter[name]) for counter in counts.values())] for name in categories],
    )
    # 按难度和失误类型选择代表例，优先展示完整系统仍未解决的问题。
    examples = {}
    for key in reversed(_NAMES):
        for case in cases[key].values():
            if not case["passed"]:
                examples.setdefault((case["category"], case["expected"], case["tier"]), (key, case))
    details = [
        _diagnosis(case, key, {k: v[case["id"]] for k, v in cases.items()})
        for key, case in examples.values()
    ]
    return "\n\n".join(
        [
            "每次失败按评分器给出的首要原因计一次。按难度和错误类别选取实例，冲突与拒答分开复盘。"
            "下列修复建议仍需复测，个别漏答也可能源于评分词未覆盖同义改写。",
            table,
            *details,
        ]
    )


def _source_positions(evidence: dict) -> str:
    rows = []
    for key, data in evidence.items():
        targets = data["targets"]
        rows.append(
            [
                _NAMES[key],
                f"{data['first_two']}/{targets}",
                f"{data['found']}/{targets}",
                str(data["cited"]),
            ]
        )
    table = _table(["架构", "前两条来源覆盖", "全部来源覆盖", "引用的不同段落"], rows)
    missed = []
    for row in evidence["multi"]["misses"]:
        position = row["position"]
        where = f"列在第 {position} 条来源" if position else "没有出现在成稿来源中"
        link = "https://eason20050822.github.io/deepresearch-agent-studio/#/eval"
        missed.append(
            f"- [{row['id']}]({link}?case={row['id']}&arch=multi) 的标注段落 "
            f"`{row['target']}` {where}。"
        )
    notes = "\n".join(missed) or "所有目标段落都进入了各题的前两条来源。"
    return f"""### 关键证据排在成稿的什么位置？

对有来源标注的题目，检查答案的来源编号 [1]、[2] 能覆盖多少目标段落，再检查完整来源表。按题内的文档和段号去重，重复引用不加分。Direct 无来源表，未参与这项诊断。

{table}

多智能体的前两条来源仍需复查的项目如下。

{notes}

段落出现在来源表里，不代表摘要已经准确表达了其中的事实。未标注段落也可能提供必要背景。这个检查用于定位阅读顺序问题，不改变任务的通过判定。"""


def _diagnostics(results: dict) -> str:
    retrieval = results["retrieval"]
    names = {"bm25": "BM25", "vector": "Vector", "rrf": "RRF", "hybrid": "Hybrid"}
    count = retrieval["targets"]
    methods = []
    misses = []
    for row in retrieval["ranking"]:
        method = names[row["mode"]]
        methods.append([method, *(f"{n}/{count}（{n / count:.1%}）" for n in row["hits"].values())])
        for miss in row["misses"]:
            targets = "、".join(miss["missing"])
            returned = "、".join(miss["returned"])
            misses.append(
                f"- {method} 在 {miss['id']} 的前五名中缺少 `{targets}`。实际返回 `{returned}`。"
            )
    rankings = _table(["原题直接检索", "Recall@1", "Recall@3", "Recall@5"], methods)
    pair = results["refinement"]
    rows = []
    for mode, label in (("disabled", "禁用补查"), ("default", "允许补查")):
        s = pair[mode]
        rows.append(
            [label, f"{s['passed']}/{pair['total']}", f"{s['tokens']:,.1f}", str(s["tools"])]
        )
    costs = _table(["多智能体设置", "通过题数", "每题估算 Token", "工具调用总数"], rows)
    changed = (
        f"开启后新增通过 {len(pair['gained'])} 题，新增失败 {len(pair['lost'])} 题。"
        if pair["gained"] or pair["lost"]
        else "两种设置逐题通过情况一致。这批数据不能证明额外补查提高了完成率。"
    )
    return f"""### 原始查询在第几名找到了证据？

取有原文标注的 {retrieval["questions"]} 题，逐题按文档和段号去重，得到 {count} 个目标段落。对原始问题直接检索，统计前 K 个候选覆盖的目标段落总数除以 {count}。无答案题不进分母。这里不拆分问题、不注入工具故障。

{rankings}

{chr(10).join(misses) or "四条路径均在前五名内找到全部标注段落。"}

可以在「知识库与工具」粘贴原题复查。最终研报还会使用子问题检索，原题的一个排名不足以判断整条任务是否成功。标注只列出出题时使用的段落，未标注的片段也可能相关。

{_source_positions(results["evidence"])}

### 保留核查，只关闭补查会怎样？

主对照之外，额外执行 {pair["total"]} 次独立研究。保持题目、规划、索引、核查、工具故障和写作路径不变，仅将 `max_reflections` 从 2 调为 0。单次工具失败后的退避重试照常启用。对照明细保存在 JSON 的 `refinement.cases`。

{costs}

{changed} 关闭补查仍然保留 Critic 的拒答和冲突判定，因此这项实验无法单独衡量核查器的贡献。"""


def _experiments() -> str:
    def summary(filename: str) -> dict:
        return json.loads(Path(__file__).with_name(filename).read_bytes())["summary"]

    hop = summary("hop_results.json")
    groups, delta = hop["groups"], hop["delta"]
    model = summary("real_llm_results.json")
    direct, harness = model["direct"], model["harness"]
    control = summary("real_refine_control.json")
    base, pinned = control["harness"], control["pinned"]
    return f"""## 独立实验 · 补查与本机模型

以上 30 题的计分和对照保持原样。下面两个实验分别回答不同问题。它们的分母、Token 口径和计时独立，部分题目重用，不能相加。

### 有中间线索时，定向补查比重复搜索多解决几题？

[12 题挑战集](../backend/eval/hop_challenge.json)要求先从项目书目抽取论文编号，再找同编号的定量摘要。32 份资料在第一轮已全部可搜。BM25、向量、RRF 和混合重排逐题检查全部正分候选，原题都不能召回目标摘要。

Single-ReAct 通过 {groups["react"]["passed"]}/12，关闭补查通过 {groups["no_refine"]["passed"]}/12，定向补查通过 {groups["full"]["passed"]}/12。重搜原题与定向补查都执行 {groups["full"]["searches"]} 次检索，重搜原题通过 {groups["repeat"]["passed"]}/12。定向补查相对关闭补查净增 {delta["percentage_points"]:g} 个百分点，每题多 {delta["tokens"]:,.2f} 个估算 Token 和 {delta["latency_ms"]:.3f} ms。

这是控制词汇重叠的机制实验。能证明该策略在这些书目依赖题上补齐了证据，不能把原表多通过的 8 题归因于补查。[方法、逐题原文与局限](HOP_ABLATION.md) · [四组完整记录](../backend/eval/hop_results.json)

### 真实 7B 模型接入后，质量和成本如何变化？

使用同一份 Qwen2.5-Coder 7B Instruct Q4_K_M 权重，4 道多跳、4 道冲突或拒答、4 道二跳。主判分沿用事实词组、预期行为和已写角标的校验。闭卷回答没有引文时不扣分。研究流程的二跳双源核验另计 {harness["chain_supported"]}/4。

| 路径 | 通过 | 请求总数 | 每题实际 Token | 每题平均墙钟 |
| --- | ---: | ---: | ---: | ---: |
| Real-LLM Direct | {direct["passed"]}/12 | {direct["requests"]} | {direct["mean_tokens"]:,.2f} | {direct["mean_ms"] / 1000:.2f} s |
| Real-LLM + Harness | {harness["passed"]}/12 | {harness["requests"]} | {harness["mean_tokens"]:,.2f} | {harness["mean_ms"] / 1000:.2f} s |

配对结果为 {model["wins"]} 胜、{model["losses"]} 负、{model["ties"]} 平。真实用量取服务端返回，包含重试。两臂访问资料和调用次数不同，无法单独归因给 Critic。[真实失败案例](REAL_LLM_REPORT.md) · [请求与回包](../backend/eval/real_llm_results.json)

### 补查词已经确定，还需要模型复制一次吗？

首批研究流程中，有 {harness["block_types"].get("query_drift", 0)} 次输出改写了指定补查词。保留首批所有失败，再对同一批题重新推理。仅在宿主直发组，第一次补查调用由宿主直接向工具传入 Critic 已确定的查询，检索后仍由真实模型选段。

同批直连 {control["direct"]["passed"]}/12，原 Harness {base["passed"]}/12，宿主直发 {pinned["passed"]}/12。直发与原流程配对有 {control["wins"]} 胜、{control["losses"]} 负、{control["ties"]} 平。每题平均用量从 {base["mean_tokens"]:,.2f} 变为 {pinned["mean_tokens"]:,.2f} Token。这里针对已观察到的错误复测原题，不能当作独立盲测。两个批次的机器负载不同，不跨批比较耗时。[复测档案](../backend/eval/real_refine_control.json)

```bash
python -m backend.eval.run_hop_ablation --check
python -m scripts.run_real_llm_eval --check
python -m scripts.run_real_llm_eval --check --refine-control
```

第一条重跑离线消融。后两条以存档回包复核状态机和判分，不启动模型。真正重新推理请使用[本机复现实验协议](REAL_LLM_PROTOCOL.md)。"""


def _blind_appendix() -> str:
    """仅读取另一份封存报告的数字。任何输入、判分及抽样仍由冻结模块定义。"""
    path = Path(__file__).parent / "blind_v3" / "results.json"
    study = json.loads(path.read_bytes())
    s = study["summary"]
    paths = ("单轮闭卷", "原研究流程", "宿主直发补查", "直发与反证审校")
    rows = []
    for key, name in zip("ABCD", paths, strict=True):
        m = s["arms"][key]["metrics"]
        accuracy, caught = m["accuracy"], m["catch"]
        rows.append(
            f"| {key} {name} | {accuracy['total']}/{accuracy['count']} "
            f"| {accuracy['low'] * 100:.2f}% 至 {accuracy['high'] * 100:.2f}% "
            f"| {caught['total']}/{caught['count']} "
            f"| {m['tokens']['estimate']:,.3f} | {m['latency_ms']['estimate'] / 1000:.2f} s |"
        )
    differences = []
    for name in ("C-B", "D-C"):
        paired = s["contrasts"][name]["paired"]
        p = paired["holm_p"]
        verdict = "达到显著性标准" if p < 0.05 else "未达显著性标准"
        differences.append(
            f"- {name}　{paired['wins']} 胜、{paired['losses']} 负、{paired['ties']} 平，"
            f"Holm p = {p:.6g}，{verdict}。"
        )
    additions = s["arms"]["D"]["metrics"]["new_catch"]
    return f"""## 冻结后的独立盲测 · 24 题 × 4 组

以下数据单独计算，原 30 题的分母与结果保持不变。新题在[代码与协议冻结](V3_PROTOCOL.md)后编写，书目追溯、年份更新、口径陷阱、例外与拒答各六题。用同一份本机 7B 权重完成 {study["tasks"]} 个任务，保留全部 {study["requests"]} 次模型调用。

| 组 | 通过 | 准确率 95% 区间 | 反证捕获 | 每题真实 Token | 每题墙钟 |
| --- | ---: | --- | ---: | ---: | ---: |
{chr(10).join(rows)}

按题配对、分层自举 5,000 次。四组准确率的六个两两比较共用一组 Holm 校正，以下两项在制题前指定。

{chr(10).join(differences)}

D 组有 {additions["total"]}/{additions["count"]} 条预标反证由新增查询首次发现，随后写入主结论并正确引用。上表的反证捕获还包含研究者早已找到的材料。D-C 同时改变证据图、检索和终稿裁决。要分析额外检索，请查同一初稿的 S、R 两项对照。

[全部指标、区间和逐题结果](BLIND_V3_REPORT.md) · [一手材料](BLIND_V3_SOURCES.md) · [真实失败复盘](REAL_LLM_REPORT.md) · [交互看板](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&view=pairs)"""


def render_report(results: dict) -> str:
    """与 results.json 使用同一次运行的分子、分母、原始输出和计时。"""
    by_id = {a["id"]: a for a in results["architectures"]}
    architectures = [by_id[k] for k in _NAMES]

    def by_tier(case: dict) -> tuple[int, str]:
        return list(_TIERS).index(case["tier"]), case["id"]

    cases = {k: {c["id"]: c for c in sorted(by_id[k]["cases"], key=by_tier)} for k in _NAMES}
    questions = cases["multi"]
    count = len(questions)
    expected = Counter(c["expected"] for c in questions.values())
    turns = sum(bool(c["reflections"]) for c in questions.values())
    matrix = _table(
        ["题号", "题目", *_NAMES.values()],
        [
            [key, c["question"], *(_status(group[key]) for group in cases.values())]
            for key, c in questions.items()
        ],
    )
    multi = by_id["multi"]["summary"]
    return f"""# DeepResearch Studio 离线评测报告

在同一套 {count} 题中，多智能体通过 **{multi["passed"]}/{count}** 题，命中 **{multi["fact_hits"]}/{multi["fact_total"]}** 条标注事实。共有 {turns} 题进入补查。这里衡量的是固定语料上的检索、核验和任务编排，结果不能外推到开放网络或其他大模型。

本轮生成于 `{results["generated_at"]}`，运行环境为 {results["environment"]}。完整回答、引用编号与计量保存在 [逐题结果](../backend/eval/results.json)。

## 1. 三种架构的实测表现

{_summary(architectures)}

括号内给出分子和分母。横线表示没有可计量的机会，例如 Direct 不产生引用，也不触发工具故障。把横线写成 0% 或 100% 都会误导读者。

{_comparison(cases)}

## 2. 如何读懂这次实验

- **Baseline-Direct** 只进行一次离线回答，依靠少量通用先验，不查索引，不运行核查器。
- **Single-ReAct** 让一个研究者根据观察选择工具，最多选取三个片段，不拆解问题，也不经 Critic 复核。
- **DeepResearch-MultiAgent** 运行完整的规划、并发研究、证据核查、按需补查和写作流程。两组可检索架构共用工具注册与故障处理机制。

三组各执行同一份[题集](../backend/eval/dataset.json)一次，共 {count * len(architectures)} 次任务。每题轮换三组的执行顺序，各次任务使用独立的内存数据库。题集中有 {expected["answer"]} 道可回答问题、{expected["conflict"]} 道模拟来源冲突和 {expected["abstain"]} 道应当拒答的问题。故障注入题属于可回答问题。

{_tiers(architectures)}

### 七项指标的判分口径

1. **任务完成率**按通过题数除以全部题数。需要运行完成、正文非空、行为符合预期、所有标注事实均命中，且已写出的角标都有效。允许无角标基线按答案内容过关。
2. **关键事实召回率**按全体命中事实数除以全体标注事实数。评分器去除标题、来源列表等内容，忽略大小写与空白。每条事实的所有词组都要出现，组内可匹配任一备选表达。拒答题没有标注事实。
3. **引用溯源准确率**按有效角标出现次数除以全部正文角标出现次数。编号应唯一对应工具实际返回的原始片段，元数据应与索引一致，引用处陈述应受原文支持。冲突归纳句单独检查同主体同口径异值。差值复算句要求两个已标注的不同主体使用同一指标、口径和单位，评分器再用十进制算术验证方向和数值。该指标不衡量未加引用的陈述比例。
4. **幻觉拦截与拒答率**只统计冲突和无答案题。冲突题须保留两方事实并指出分歧。拒答题须明确说明资料不足，且不能补写题目没有的数字。
5. **工具故障自愈率**只统计注入且实际观测到故障的题目。需通过重试或降级拿到有效片段，并且最终通过该题。
6. **平均延迟**按每题 `perf_counter_ns` 实测耗时换算成毫秒后取算术平均。计时包含模型决策、工具重试与轨迹写入，排除建索引、建空表和判分。线程调度、退避等待和机器负载会影响结果。
7. **平均 Token**按每题累计的模型输入与输出估算量取平均。每个非 ASCII 字符计约 1 Token，每 4 个 ASCII 字符计约 1 Token。真实服务的分词、价格和推理延迟需另测。

## 3. 工具故障专项

{_faults(cases)}

注入次数按任务统计，多条并发分支可以分别遇到故障。熔断后可能直接切换本地回退路径，因此重试次数与注入次数不必相同。

## 4. 逐题结果

题号 B、M、A 分别对应基础检索、多跳对比、对抗与故障。通过拒答或标出冲突，同样属于正确完成任务。

{matrix}

## 5. Bad Case 复盘

{_bad_cases(cases)}

## 6. 检索诊断与补查消融

{_diagnostics(results)}

## 7. 复现与适用范围

在仓库根目录、已安装依赖的 Python 环境中运行以下命令，刷新 JSON 和本报告。

```bash
python -m backend.eval.run_benchmark
```

| 输入 | SHA-256 |
| --- | --- |
| 题集 | `{results["dataset_sha256"]}` |
| 语料 | `{results["corpus_sha256"]}` |

运行 `python -m backend.eval.run_benchmark --check` 可只读复测。程序会逐题比较结果，忽略运行环境、生成时间和机器耗时。可沿[评分器](../backend/eval/metrics.py)的 `score_case` 或[诊断脚本](../backend/eval/diagnostics.py)逐项检查。

题集由本地资料构建，适合回归测试。词组可能出现在错误语境中，逐字引用也无法保证来源本身正确。模拟冲突的指标和口径已有结构化标注。要判断泛化能力，下一步应冻结实现，补充独立盲测题，人工核验未引用的断言，并在固定模型、预算和多次重复实验下复测。

{_experiments()}

{_blind_appendix()}
"""
