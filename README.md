# DeepResearch Studio

[![CI 与 Pages](https://github.com/eason20050822/deepresearch-agent-studio/actions/workflows/deploy-pages.yml/badge.svg?branch=main)](https://github.com/eason20050822/deepresearch-agent-studio/actions/workflows/deploy-pages.yml)
[![GitHub Pages](https://img.shields.io/badge/GitHub_Pages-Demo-087f72)](https://eason20050822.github.io/deepresearch-agent-studio/)
[![MIT License](https://img.shields.io/badge/License-MIT-2563eb)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI 与 SSE](https://img.shields.io/badge/FastAPI-SSE-007F73?logo=fastapi&logoColor=white)
![React 与 TypeScript](https://img.shields.io/badge/React-TypeScript-1769aa?logo=react&logoColor=white)

**一份报告每句话都有出处，为什么还会答错？** 这套纯 Python 多智能体系统把结论拆到主体、时间、数值和统计口径，主动搜反例，让你点开每句话核对原段。

**[在线逐句审校](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=demo)** · [四组盲测](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&view=pairs) · [研究工作台](https://eason20050822.github.io/deepresearch-agent-studio/) · [运行轨迹](https://eason20050822.github.io/deepresearch-agent-studio/#/trace) · **[离线 ZIP](https://eason20050822.github.io/deepresearch-agent-studio/standalone/DeepResearch-Studio.zip)** · [3 天上手](docs/STUDY_PLAN_3DAYS.md)

- **[冻结后新题盲测](docs/BLIND_V3_REPORT.md)**　同一台机器跑 Qwen2.5-Coder 7B，闭卷、原流程、宿主直发、完整 v3 分别通过 **3/24、14/24、15/24、20/24**。两项主要比较经校正均未达显著。
- **[反证从哪里来](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&view=pairs&metric=catch)**　v3 将 **14/16** 条预标反证写进主结论。全部 16 条在反查前就已召回，追加 101 次检索带来的新捕获为 **0**。
- **[离线回归](https://eason20050822.github.io/deepresearch-agent-studio/#/eval)**　完整流程和关闭补查都过 **30/30**。[独立二跳消融](docs/HOP_ABLATION.md)中，关闭补查与等次数重搜原题均为 0/12，沿论文编号补查为 12/12。

[![声明审校教学例。22 万与 23 万来自同期不同来源，12 万来自更早年份。两条冲突证据各自保留](docs/assets/claim-audit.png)](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=demo)

## 90 秒在线体验

1. **0–30 秒**　打开[虚构教学例](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=demo)。点 S1、S2，观察支持和反驳的连线怎样互换。点 S5 看周末与工作日为何要分开报。
2. **30–60 秒**　在「最小证据覆盖」先移除 E2，再移除 E4。一个有备用段落，另一个会让 S1 失去支撑。在[覆盖练习](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=demo&example=cover)对比贪心与精确解。
3. **60–90 秒**　对照[答对的 V01](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V01)和[答错的 V06](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V06)。前者用 2025 年读数换掉旧值，后者每句话都有据，却用测试集总量回答一个子集问题。

## 断网演示或本机运行

**只做演示**　下载 [ZIP](https://eason20050822.github.io/deepresearch-agent-studio/standalone/DeepResearch-Studio.zip)，解压并双击 `DeepResearch-Studio.html`。一个文件含 5 份完整回放、[158 个知识库片段](https://eason20050822.github.io/deepresearch-agent-studio/#/knowledge)、四个评测页签和独立的 88 张盲测卡片。脚本、字体、原始回包均内嵌。打开外部来源链接仍需联网。

**运行自己的课题**　准备 Python 3.10+ 和 Node.js 22.12+（推荐 24），在仓库根目录打开 PowerShell。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_local.ps1
```

首次安装需要联网。脚本打开[本机工作台](http://127.0.0.1:5173/?local=1#/studio)，默认无需 GPU 或密钥。试试「人工审批大纲」，修改子问题、批准，再核对调用树里的输入。按 **Ctrl+C** 关闭服务。

| 模式 | 能做什么 | 数据去向 |
| --- | --- | --- |
| Pages / 单文件 | 回放、查段落、试撤证据、查看 7B 请求、导出报告和评测 JSON | 浏览器内计算，审批大纲只读 |
| 本机离线 | 自拟课题、编辑大纲、执行工具、查看历史、审校自己的卡片 | 普通研究默认写入 `var/studio.sqlite3`，专用审校接口只用内存 |
| 真实 API | 模型参与规划、选工具、复核和写作排序，宿主校验结构与引用 | 兼容接口会收到问题、偏好与选中证据，可能计费 |

<details>
<summary>其他系统、启动参数、模型配置与数据边界</summary>

macOS / Linux 可从仓库根目录手动启动。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
python -m scripts.serve
```

- Windows 脚本支持 `-NoBrowser`、`-SkipInstall` 和 `-SmokeTest`。最后一项用内存数据库检查报告、SSE 与引用后退出。[本机接口文档](http://127.0.0.1:8000/docs)
- 在「API 设置」依次填地址、模型、密钥，或复制 [`.env.example`](.env.example) 为 `.env`。客户端追加 `/chat/completions`，模型需返回 JSON。只填密钥会使用 `https://api.openai.com/v1`。换地址会清除临时密钥。
- 远程接口要求 HTTPS。免密 Ollama 可填 `http://127.0.0.1:11434/v1` 和已安装的模型，选「真实 API」。单价默认 0，实际费用看供应商账单。
- 联网补查默认关闭。开启后，有 `TAVILY_API_KEY` 时使用 Tavily，否则尝试 DuckDuckGo。遇到验证页、授权失败或限流时，该任务停止联网重试，回退本地 BM25。
- 本机服务为单用户单进程，请只绑定回环地址。`STUDIO_DB` 指定数据库位置。正文和轨迹会保存，密钥不进入任务快照。

</details>

## 声明级证据图与反证检索

原来的 Critic 核对引用，也会要求补查缺失证据。v3 还会追问已经有依据的结论。哪怕原句完全正确，换一个年份、一个分母，答案也可能改变。

| 在哪里查 | 可以核对什么 |
| --- | --- |
| [原子声明](backend/claims/atoms.py) · [图上裁决](backend/claims/resolve.py) | 时点和口径能否匹配。相同条件下的不同读数并列保留，范围不同则分别陈述。 |
| [Falsifier](backend/claims/falsifier.py) · [写作前后](backend/claims/engine.py) | 每条提名发起反向、近期和例外三类查询。宿主直接执行一轮，保留原始初稿，再逐句收窄或拒答。 |
| [最小证据覆盖](backend/claims/cover.py) · [报告生成](backend/claims/graph.py) | 用最少几段能支持全部可发布声明，哪些段落不能缺，哪些只有单一来源。争议双方各需证据。 |

从 `python -m scripts.audit_claims` 开始，或加 `--research` 从规划运行。[用自己的材料审校](docs/CLAIM_AUDIT.md)有可复制的短例子。v3 通过专用引擎和审校接口启用，适用于可拆成明确字段的受控卡片。普通工作台与原 30 题仍走原四角色流程。

## 用 24 道新题检验两次改动

早期 [4/12 → 11/12](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A01) 来自看过失败后的同题复测。本轮先发布[冻结标签](https://github.com/eason20050822/deepresearch-agent-studio/tree/v3-falsifier-freeze)，再制作并[单独封存题目](https://github.com/eason20050822/deepresearch-agent-studio/commit/03eeec2b9731ffb2287212789f3742883788163e)和 [88 张资料卡](docs/BLIND_V3_SOURCES.md)。四组共 96 次真实运行，[762 次模型请求和回包](backend/eval/blind_v3/raw/)全部保留。

| 预先约定的比较 | 同题胜 / 负 / 平 | 准确率差，95% 配对自举区间 | Holm p |
| --- | ---: | --- | ---: |
| C − B　让宿主直接执行补查词 | 1 / 0 / 23 | +4.17 个百分点 [0.00, +12.50] | 1.000 |
| D − C　再加证据图、反证检索与审校 | 5 / 0 / 19 | +20.83 个百分点 [+8.33, +33.33] | 0.125 |

**多过的五题怎样解释？** 三题更新了年份，一题补全反例，一题改为拒答。固定 D 初稿，只用反查前的证据重新裁决，仍然通过相同的 20 题。这里能看到整理既有证据的价值，额外搜索的独立收益尚未得到验证。

完整组每题平均用 4,615.125 个实际 Token 和 10.84 秒。44 条断言都能回查，也都只有一组来源。盲测未出现同口径异值，首页的冲突与备用证据用虚构材料演示。制题和开发由同一项目完成，无法排除模型预训练时见过公开文献。

**一条证据怎样丢了又找回来？** 在 [V01 选中 C29](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=V01&claim=s1&proof=card29)，点图下的 #4 和 #9。研究员收到了新值，Writer 只收到旧值。终稿从工具记录里补回了新值。

**不提供答案键也能复原吗？** 完整克隆后运行 `python -m scripts.check_blind_isolation --check`。执行进程从 Git 取冻结版后端，新题目录只有题面和语料。外层核对原始请求后才给出对应回包。全部 96 条路径可离线重建，含失败记录。[隔离回放脚本](scripts/check_blind_isolation.py)

[配对结果与全部区间](docs/BLIND_V3_REPORT.md) · [5,000 次抽样的误差有多大](docs/BOOTSTRAP_AUDIT.md) · [逐题失败复盘](docs/REAL_LLM_REPORT.md) · [评分口径和限制](docs/V3_PROTOCOL.md) · [原始结果](backend/eval/blind_v3/results.json)

## 从问题到证据

[![研究工作台实拍。四路检索汇入 Critic，补查一轮后生成带引用的报告](docs/assets/studio.png)](https://eason20050822.github.io/deepresearch-agent-studio/)

```mermaid
flowchart LR
    Plan["Planner 拆题"] --> Gate{"人工审批？"}
    Gate -->|是| Edit["修改并批准"]
    Gate -->|否| Work["Researcher 按依赖并发"]
    Edit --> Work
    Work --> Check["Critic 核对原句、口径和冲突"]
    Check -->|缺证且有预算| Retry["定向补查"]
    Retry --> Work
    Check -->|通过或达到上限| Write["Writer 生成报告或说明缺口"]
```

| 从代码验证 | 机制 |
| --- | --- |
| [手写状态机](backend/core/engine.py) · [调度](backend/core/state.py) | 同层并发、按计划顺序合并，失败时取消同批任务。默认最多补查两轮，缺口和证据均无变化时提前停止。 |
| [混合检索](backend/rag/index.py) · [浏览器实现](frontend/src/lib/search.ts) | 50 篇有公开来源的中文研究卡和 4 条标注的模拟冲突样本。BM25 与轻量向量分别计分，RRF 按排名融合，按相关性与来源权重重排。 |
| [研究者](backend/core/researcher.py) · [核查器](backend/core/critic.py) · [写作](backend/core/writer.py) | 每个子任务最多 3 次工具动作。核对主体、时间与单位，在全部观察中寻找同口径反证，给已核实的段落编号。 |
| [工具注册](backend/tools/registry.py) · [受限计算](backend/tools/calc.py) | 检索、联网、计算、长期记忆四种工具共用参数校验、超时、退避与熔断。`GET /api/mcp/tools` 导出 MCP 风格 JSON Schema，未实现完整 JSON-RPC 会话。白名单 AST 在进程内执行。 |
| [上下文压缩](backend/core/context.py) · [Trace](backend/observability/trace.py) · [SSE](frontend/src/lib/transport.ts) | 压缩观察历史并保留原始证据。通过 SQLite 事件序号断线续传，实时运行和静态回放共用同一套事件处理逻辑。 |

## 评测结果与局限

[![实测评测看板，包含分层完成率、能力雷达和原始分母](docs/assets/eval.png)](https://eason20050822.github.io/deepresearch-agent-studio/#/eval)

基础检索、多跳对比、对抗与故障三组各 10 题。三套架构执行 90 次任务，另做 30 次关闭补查的配对实验。[逐题 JSON](backend/eval/results.json) · [评测报告与失败复盘](docs/EVAL_REPORT.md)

| 架构 | 通过题数 | 标注事实 | 有效角标 | 拒答与冲突 | 故障恢复 | 平均耗时 | 每题估算 Token |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline-Direct | 4/30 | 9/49 | — | 0/6 | — | 0.84 ms | 188.2 |
| Single-ReAct | 22/30 | 46/49 | 78/78 | 1/6 | 4/4 | 18.12 ms | 1,668.6 |
| DeepResearch-MultiAgent | 30/30 | 49/49 | 204/204 | 6/6 | 4/4 | 32.92 ms | 8,137.3 |

**补查带来了多少收益？** 关闭补查后仍通过 30 题，工具调用从 222 次降至 208 次。这组实验无法把多通过的 8 题归功于补查。完整流程每题估算 Token 约为 Single-ReAct 的 4.88 倍。完整成稿覆盖 38/38 个标注段落，只看前两条来源时覆盖 36/38。

**如何解读分数？** 三组均采用确定性离线决策，Direct 使用有限的闭卷规则。标注事实按词组命中计，引用按角标出现次数核验，横线表示没有可计算的分母。这些数字用于固定语料回归，不能代表商业模型能力、开放域准确率或生产延迟。

### 旧实验怎样读

| 问题 | 实测与边界 | 证据 |
| --- | --- | --- |
| 多搜一次是否就够了？ | 全部 32 份资料首轮可搜。12 题的原问题在四种模式下均未召回目标摘要。定向补查与重搜原题均执行 72 次检索，分别通过 12/12 和 0/12。语料特意保留书目依赖。 | [二跳报告](docs/HOP_ABLATION.md) · [四组记录](backend/eval/hop_results.json) |
| 真模型要付出多少代价？ | 首批 12 题中，闭卷每题 283.17 Token、11.75 秒，研究流程每题 8,156.42 Token、122.90 秒。机器同时运行其他推理作业，两组的资料与调用预算也不同。 | [实测与失败复盘](docs/REAL_LLM_REPORT.md) · [原始输入输出](backend/eval/real_llm_results.json) |
| 补查词要让模型再抄一遍吗？ | 复测同一批题，原 Harness 4/12，宿主直发 11/12。两者首轮检索与评审一致，后者少 17 次请求，总用量仅少 37 Token。这是看过失败后的同题诊断。 | [复测协议](docs/REAL_LLM_PROTOCOL.md) · [三组原始记录](backend/eval/real_refine_control.json) |

[![H01 从项目书目到论文摘要的证据链](docs/assets/hop.png)](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=hop&case=H01)

## 构建与复现

仅生成离线文件时，在仓库根目录运行以下命令。`standalone/` 下会同时生成 `DeepResearch-Studio.html` 和仅含它的 ZIP。构建过程不改写常规 Pages 的 `frontend/dist`。

```bash
npm --prefix frontend ci
npm --prefix frontend run build:offline
```

<details>
<summary>运行后端、基准复现及两套 Playwright 验收</summary>

安装开发依赖并激活虚拟环境，退出开发服务。常规测试使用 8000 和 4173 端口，若 4173 被占用，可设置 `$env:STUDIO_TEST_PORT='5173'`。单文件测试不启动服务器。

```bash
python -m ruff check
python -m pytest -q
python -m backend.eval.run_benchmark --check
python -m backend.eval.run_hop_ablation --check
python -m scripts.run_real_llm_eval --check
python -m scripts.run_real_llm_eval --check --refine-control
python -m scripts.freeze_v3 --check
python -m scripts.freeze_v3 --check-history
python -m scripts.run_blind_v3 --validate
python -m scripts.check_blind_isolation --check
python -m scripts.run_blind_v3 --check --check-history
python -m scripts.report_blind_v3 --check
python -m scripts.audit_bootstrap --check
python -m scripts.export_demo --check
cd frontend
npm ci
npm run typecheck
npm run build
npm run build:offline
python ../scripts/check_standalone.py
npx playwright install --only-shell chromium
npm run test:e2e
npm run test:offline
cd ..
python -m scripts.pages_release --prepare
python -m scripts.pages_release --check
```

真模型的 `--check` 只读复核归档回包。核对 Git 顺序需要完整克隆和冻结标签。独立复现请按[盲测协议](docs/V3_PROTOCOL.md)和[运行收据](docs/BLIND_V3_REPORT.md)另选目录，不覆盖首批。

Linux 首次安装 Chromium 可加 `--with-deps`。`--check` 复跑后对照已有结果，不改写快照。另存实验可用 `python -m backend.eval.run_benchmark --output-root .local/retest`。推送 `main` 后，[Pages 工作流](.github/workflows/deploy-pages.yml)验证常规站点和断网单文件，发布网页与仅含 HTML 的 ZIP。

**核对线上版本**　在发布对应的完整克隆里运行 `python -m scripts.pages_release --online`。它只读官方 Pages，逐项检查[发布清单](https://eason20050822.github.io/deepresearch-agent-studio/release.json)里的提交、静态资源、HTML 与 ZIP，并将 15 份数据与仓库对照。清单可发现新旧版本混用，不能替代独立数字签名。

用 `npm --prefix frontend run test:pages` 检查线上交互。复测实际下载的 HTML 时，将 `STUDIO_TEST_HTML` 指向解压后的完整文件路径，再运行 `npm --prefix frontend run test:offline`。脚本把它单独复制到临时目录，断网检查。

</details>

[3 天零基础手册](docs/STUDY_PLAN_3DAYS.md) · [完整架构与源码导读](docs/ARCHITECTURE_AND_WALKTHROUGH.md) · [3 套 STAR 简历与 34 道面试题](docs/INTERVIEW_PLAYBOOK.md) · [MIT 许可](LICENSE)

## AI Agent 全栈作品集矩阵

| 项目 | 可以现场验证的问题 | GitHub | 在线 Pages |
| --- | --- | --- | --- |
| **DeepResearch-Studio** | 同一句话能被哪些材料支持、限制或推翻？ | [源码](https://github.com/eason20050822/deepresearch-agent-studio) | [反证审校](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=blind&case=demo) |
| **RepoPilot-Agent** | 补丁引入回归后，如何撤销并重新定位？ | [源码](https://github.com/eason20050822/repopilot-coding-agent) | [修复案例 034](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3) |
| **DataOps-GuardAgent** | 实付额上升，净 GMV 为什么下降？检查只读 SQL 和下钻证据。 | [源码](https://github.com/eason20050822/dataops-guard-agent) | [智能问数](https://eason20050822.github.io/dataops-guard-agent/#/ask) |
| **AgentKernel-OS** | 进程崩溃后，如何从检查点恢复并比较两条执行分支？ | [源码](https://github.com/eason20050822/agentkernel-os) | [时间旅行](https://eason20050822.github.io/agentkernel-os/#/fork) |
