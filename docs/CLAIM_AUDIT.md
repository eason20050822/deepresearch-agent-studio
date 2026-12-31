# 用一份有问题的草稿，读懂声明级审校

[打开教学例](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=demo) · [查看输入文件](../examples/claim_audit.json) · [看真实盲测](BLIND_V3_REPORT.md)

澄湖的年报写着日均客流 12 万人次。这个数字有出处，却答不了“最近一期的客流是多少”。后一年有两份新材料，一份写 22 万，另一份写 23 万。现在该改成哪个数字？

选中左侧 **S1**。中间的图从一条声明连到三份材料。右边把旧年份、原数值与新读数放在一起。再点 **S2**，原来支持 22 万的材料就成了反例。两条同口径记录不能同时代表唯一真值，所以终稿保留双方的数字和引文。

本页所有澄湖数据均为虚构。网页和断网版直接读取真实审校器对四组教学材料的输出，评分器不读取这些练习。

## 三分钟做四次干预

| 在界面上操作 | 先预测，再核对 |
| --- | --- |
| 选择「全部资料」 | 查客流的 S1、S2。有新材料时把 2022 年留在溯源记录里，2023 年两条各自标为有争议。 |
| 切到「撤掉第二个客流读数」 | 剩下 22 万一项。再切「撤掉两条新客流」，此时本资料库能证明的最近一期退回 2022 年。 |
| 回到「全部资料」，选择 S5 和 S6 | 周末准点率 81% 与工作日 92% 的分母不同。站务表写 16 小时，草稿却写 19 小时，且没有经过提名与反查的对应断言。拒答该项。 |
| 在「最小证据覆盖」模拟移除 E2，再移除 E4 | E7 可替代 E2，两个同署名副本不能算交叉验证。删除 E4 时，S1 失去支持。此处只重算剩余支持边，不改写已存报告。 |

**上方换资料，下方删支持边。** 前者展示对另一组材料重新审校的结果，结论可能改变。后者固定终稿，检验证书中的依赖关系。每次更换材料后卡号按当次清单重排。

试着让一整个来源失效。先点击 E2，再切到「同署名」。E7 和 E2 都来自工作日统计，S4 失去了最后一份支持。切到「多段自选」，加上 E4，S1 也失去支持。回到 [V08](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V08) 选「同一网站」，点 C77，三组旅客的数据会一起失去支撑。三张卡取自同一份公报。

模拟按相同署名或相同网址主机名直接选段，主机名忽略 `www.`。原始单源标记由后端在每项义务内合并署名或主机名相同的来源。模拟只更新剩余支持段的最小解，不重写判决，不把撤下反方证据当成争议自动消失。[浏览器侧独立穷举](../frontend/tests/coverage.spec.ts)逐图检查所有撤证组合。

## 用七条声明试一次贪心

打开[最小覆盖练习](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=demo&example=cover)。这一组虚构材料在盲测结束后专为教学添加。网页用冻结的审校器预先计算了证书，左上方的尝试只改变浏览器中的选项。原始输入见 [cover_exercise.json](../examples/cover_exercise.json)。

| 操作 | 原段怎样覆盖声明 |
| --- | --- |
| 点 E1，再选到七项全有支撑 | E1 看似划算，一次覆盖前四条。余下客流、准点率、投诉量各需另一段，至少要四段。 |
| 清空，选 E2、E3、E6 | E2 与 E3 恰好覆盖前六项，E6 给出投诉量。这是全部 64 种组合里唯一的三段解。 |
| 下方模拟移除 E2 | 所有声明仍能找到依据，最少段数从三段回到四段。 |
| 改为移除 E6 | S7 失去唯一支撑，增加其他引文也无法补回。 |

`python -m scripts.audit_claims examples/cover_exercise.json --json` 会重建图和覆盖证书。用 `python -m pytest -q tests/test_blind_release.py -k cover_practice` 检查所有子集。盲测结果与这些练习的成败无关。

## 在真实记录里试三步

1. 打开 [V01](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V01)。对照左侧四元组和右侧的改写内容。C29 给出较新的 692 GW。看它第一次出现在哪一轮，再点 C44 比较 585 GW 的观测期。两条原句各自在自己的年份成立。
2. 打开 [V08 的 S2](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V08&claim=s2)，在「换一组材料，答案变了吗？」点 C。国内旅客的负增长出现在 C 的证据表，却没有进入它的摘要和结论。换回 S，发现原观察已经够用。栏目里的“新”只说明某段首次出现的阶段。
3. 对照 [V06](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V06) 和 [V21](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V21)。两题都缺少用户要的那一小组数据。V21 拒答，V06 仍列出三种集合的总量。逐句有据与独立判分在这里给出了不同的信号。

### 查清模型手里到底有哪些材料

打开 [V01 的 C29](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V01&claim=s1&proof=card29)，在图下找「模型收到过这段吗？」。左边列出 Researcher 在第 4、5、7 次请求里收到的片段。点 **#4**，输入中高亮 C29 的完整编号，但模型在输出中选了 C44。点「回到 S1 · C29」，再看 **#9**。Writer 只收到 C44 的旧值。最后点图中的 **C44**，对比两张卡经过的环节。

[![V01 的新旧年份、支持边、第一条工具记录和各次模型输入。Writer 没收到 C29，主结论仍能从原观察补回](assets/model-path.png)](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V01&claim=s1&proof=card29)

**两种编号用法不同。** “工具记录 #1”定位归档的检索数组，先按阶段和轮次分开，同轮再按查询词、模式排序。第 3 位指文段在该次结果里的名次。模型请求的 #4、#9 来自另一份调用数组。两套编号均不能替代并发计时。

界面只将编号和卡片原句一起出现的结构化字段算作输入。原始回包里有一句话，校验后仍可能留不下来。按组切换时，上方图固定为 D，下面才是所选组的调用。试试 A，闭卷组只有题面。换到 V05 的 C88，反证阶段才找到的新材料不会倒填进模型提示词。

点进[配对结果](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&view=pairs&metric=new_catch&filter=change)可筛出准确率变化的题，只查看新增反证。题号、选中的声明、对比指标、题目筛选和[某组的第几次调用](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V20&view=calls&arm=B&call=11)可以通过地址栏分享。离线版保留同一段 `#/eval?...` 即可在另一台有相同 HTML 的机器复现。浏览器地址里不会放入自填材料。

## 自己提供材料

安装依赖后从仓库根目录运行。前两条分别审校现有草稿和重新规划研究，默认都不访问模型服务。

```bash
python -m scripts.audit_claims
python -m scripts.audit_claims --research
python -m scripts.audit_claims --json
python -m pytest -q tests/test_v3_atoms.py tests/test_v3_graph.py tests/test_v3_audit.py
```

复制下面的虚构材料，保存为 UTF-8 的 `example.json`，再运行 `python -m scripts.audit_claims example.json --json`。把问题中的“最新”改成“截至2022年”，比较两次的 `graph.sentences` 和 `graph.edges`。

```json
{
  "question": "澄湖最新的日均客流是多少？",
  "draft": "澄湖在2022年，按运营日口径，日均客流为12万人次。[1]",
  "sources": [
    {"source": "示例年报甲", "text": "澄湖在2022年，按运营日口径，日均客流为12万人次。"},
    {"source": "示例年报乙", "text": "澄湖在2023年，按运营日口径，日均客流为22万人次。"}
  ]
}
```

问“最新”时应得到 2023 年的 22 万。换成“截至2022年”后应得到 2022 年的 12 万。后来的材料仍保留在图中，关系会变成 `SCOPE_MISMATCH`，不会倒灌到历史答案里。

网页输入可从[本机教学例](http://127.0.0.1:5173/?local=1#/eval?lab=blind&case=demo)展开「用自己的证据卡在本机重算」。可直接逐卡改动，也可粘贴 JSON。试着把第 5 张卡改成 21 万人次，重新审校，检查是否与第 4 张卡的 22 万人次并列。需要本机 FastAPI 和前端都已启动。两个接口均使用内存库。可点「导出本机审校结果」保存上一次成功返回的 JSON，文件含自填问题和相关材料。关闭页面或刷新之前另存自己的原始输入。

| 调用入口 | 传入内容 | 会发生什么 |
| --- | --- | --- |
| `POST /api/claims/audit` | 上面的三个字段 | 按来源顺序从 1 编号。草稿每行一句，末尾写引用。只审查草稿中的提名。 |
| `POST /api/claims/research` | `question` 和 `sources` | 从拆题、研究、Critic 补查开始。只调用内置离线策略。 |
| `python -m scripts.audit_claims example.json --research --real` | 文件加显式授权参数 | 用配置的模型执行研究，问题和检索内容会发给该端点，可能计费。与冻结实验独立。 |

每次传 1 至 48 张卡，每张一条完整记录，5 至 210 个字符。支持中文年份、季度、半年和月份。推荐句式为“主体在某年，按某范围口径，指标为数值和单位。”另一种为“某年，主体的指标（某范围）为数值和单位。”多项读数只有在主体、时期、范围都相同时才能写在同一句里。书目句式见[原子解析器](../backend/claims/atoms.py)。`url` 和 `published_at` 是可选元数据。应用不抓取卡片网址，发布日期不参与观测年份比较。

<details>
<summary>从 Python 核查三种反查是否都执行了</summary>

启动本机后端，再在项目根目录运行下面的 Python 代码。一次三方向探查可以产生多条工具调用，同一方向相同查询只执行一次。

```python
import json
from pathlib import Path
import httpx

packet = json.loads(Path("examples/claim_audit.json").read_bytes())
with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as client:
    response = client.post("/api/claims/audit", json=packet)
    response.raise_for_status()
    graph = response.json()["graph"]

for i in range(1, graph["seed_count"] + 1):
    directions = {q["direction"] for q in graph["queries"] if f"d{i}" in q["drafts"]}
    assert directions == {"opposite", "latest", "exception"}
print(graph["labels"], graph["cut"]["selected"])
```

</details>

## 进代码看五个决定

```mermaid
flowchart LR
    R["Researcher 真实观察"] --> C["Critic 核对并补查"]
    C --> P["逐句提名"]
    P --> F["Falsifier 一轮三向检索"]
    C --> W["Writer 交初稿"]
    F --> G["核对声明与原段"]
    W --> G
    G --> V["分列、收窄或拒答"]
    V --> M["精确集合覆盖"]
    M --> A["终稿逐句复核"]
```

图中两条路径区分数据来源。执行上先完成反证检索，再写初稿。反证材料交给宿主裁决，不塞回 Writer 的上下文。这样才能把**同一份草稿**放进不同证据池里复算。

1. **确定比较对象。** [`parse_sentence` 和 `atomize`](../backend/claims/atoms.py) 将一句话切为主体、观测期、核心断言（指标、取值、单位）、范围。季度和年度不能合并，论文编号保留字符串。无法安全拆分的输入会被拒绝或留下缺口。
2. **给候选找麻烦。** [`Falsifier.examine`](../backend/claims/falsifier.py) 对每个候选生成反向、近期、例外查询。全轮先排计划，最多 24 个不同候选，同方向相同查询共用调用，每次取混合检索前 8 段。降级或失败时，相应指标不能确认。检索相似度只决定候选顺序。
3. **给每条边定性。** [`relation` 和 `resolve`](../backend/claims/resolve.py) 先核对主体与指标，再看观测期、范围、单位和数值。同条件异值才连 `CONTRADICTS`。早期记录标为 `OUTDATED`。不同分母、粒度或超出所问时间的材料标为 `SCOPE_MISMATCH`。符合各字段的读数连 `SUPPORTS`。没有可比对象时不连边。
4. **回看 Writer 写了什么。** [`reconcile`](../backend/claims/graph.py) 核对被引用的候选和真实观察，留下提名、初稿、终稿与两套边。子结论分别标为 `VERIFIED`、`CONTESTED`、`SCOPE_LIMITED` 或 `INSUFFICIENT`。冲突不会自动取平均，缺少书目连接不能借用另一篇论文的读数。
5. **确定最少引用。** [`minimum_cover`](../backend/claims/cover.py) 对每条可发布声明建立义务。争议两边分别取证。优先处理候选最少的义务，枚举能覆盖它的段落，递归处理剩余义务并缓存子问题。最坏情况随义务数指数增长，适用于小图。最优解先比较段数，再用来源权重和稳定编号破平。

### 为什么最少段数和单点风险要分开算？

假设三条结论分别能由 {甲、乙}、{甲、丙}、{丁} 支持。最少需甲和丁两段。删掉甲可以改用乙、丙和丁，删掉丁就一定少一条结论。因而甲和丁都出现在每个最小解里，真正不可缺的只有丁。再把乙换成甲的转载，第一条结论仍有两段支持，却可能只依靠一家来源。

- `cut.selected` 保存当前最小解。`cut.in_every_minimum` 是所有最小解的交集。`cut.essential` 只保留删除后失去覆盖的段落。
- `cut.fragile` 以**删减前**的支持池为准，按署名或域名合并。转载、上游数据复用、同一机构跨域名仍需人工核实。
- “Minimal Evidence Cut”在这里求解的是最小集合覆盖。没有把支持边当容量，也没有运行网络流最小割。

可以独立检验这些区别。[穷举测试](../tests/test_claim_cover_exhaustive.py)给四条声明各分配四段材料中的任意非空子集，一共 15⁴ = 50,625 张有编号的图。对每张图试遍 16 种保留方案，核对最少段数、同规模解的排序、所有可行解和所有最优解的交集。测试还放进一次同署名和一次跨署名同站转载，检查来源合并。运行 `python -m pytest -q tests/test_claim_cover_exhaustive.py` 即可复核。这个范围内做的是全枚举，不计入 24 题的模型样本。

## 适用范围

普通工作台和历史对照保留原四角色路径。声明审校通过 [`GraphResearchEngine`](../backend/claims/engine.py)、专用接口和盲测 D 组显式启用。它适合条件写得清楚、能逐字段定位的研究卡。它不能替代任意自然语言的语义蕴含、跨单位换算、图表 OCR 或来源鉴真。

报告逐句有据仍可能答非所问，查到一条例外也可能没有写进主答案。请把图里的覆盖证书和[独立判分](../backend/eval/v3/score.py)分开看。教学例没有预标反证分母，不显示捕获率。
