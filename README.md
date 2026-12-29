# DeepResearch Studio

[![CI 与 Pages](https://github.com/eason20050822/deepresearch-agent-studio/actions/workflows/deploy-pages.yml/badge.svg?branch=main)](https://github.com/eason20050822/deepresearch-agent-studio/actions/workflows/deploy-pages.yml)
[![GitHub Pages](https://img.shields.io/badge/GitHub_Pages-Demo-087f72)](https://eason20050822.github.io/deepresearch-agent-studio/)
[![MIT License](https://img.shields.io/badge/License-MIT-2563eb)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI 与 SSE](https://img.shields.io/badge/FastAPI-SSE-007F73?logo=fastapi&logoColor=white)
![React 与 TypeScript](https://img.shields.io/badge/React-TypeScript-1769aa?logo=react&logoColor=white)

纯 Python 手写多智能体研究系统。沿检索原文、Critic 反馈和模型回包，复查一份报告为什么能回答、何时该补查、何时必须拒答。

**[在线 Demo](https://eason20050822.github.io/deepresearch-agent-studio/)** · [运行轨迹](https://eason20050822.github.io/deepresearch-agent-studio/#/trace) · [评测看板](https://eason20050822.github.io/deepresearch-agent-studio/#/eval) · [知识库与工具](https://eason20050822.github.io/deepresearch-agent-studio/#/knowledge) · **[下载单文件离线包](https://eason20050822.github.io/deepresearch-agent-studio/standalone/DeepResearch-Studio.zip)** · [3 天上手](docs/STUDY_PLAN_3DAYS.md)

- **[原 30 题](https://eason20050822.github.io/deepresearch-agent-studio/#/eval)**　完整流程 30/30，Single-ReAct 22/30。204 次角标均有原文支持，关闭补查也通过 30/30。
- **[独立二跳消融](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=hop&case=H01)**　关闭补查 0/12，等次数重搜原题 0/12，沿论文编号补查 12/12。比关闭补查每题多约 1,768 个估算 Token。
- **[本机 Qwen 7B 实测](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real)**　首批闭卷 2/12，Harness 4/12。[同题修复复测](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A01)中，宿主直接执行补查词后通过 11/12。两批共 563 次真实请求可查。

[![研究工作台实拍。四路检索汇入 Critic，补查一轮后生成带引用的报告](docs/assets/studio.png)](https://eason20050822.github.io/deepresearch-agent-studio/)

## 90 秒在线体验

1. **0–30 秒**　打开 [A04 的单智能体回答](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?case=A04&arch=react)。题目要比亚迪 **2032 年**实际销量，三条引用只支持 **2025 年**的销量。切换到「Multi-Agent」，看它如何指出年份缺口。
2. **30–60 秒**　在 [H01](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=hop&case=H01) 切换「重搜原题」与「定向补查」。展开实际查询，查看论文编号如何把 Whisper 项目书目连到 68 万小时的结果。
3. **60–90 秒**　打开 [A01 的真机复测](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A01)，对照原流程与宿主直发的核查反馈。再查 [A06](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A06) 第 15 次宿主直发组调用，解释为什么仍未通过。

## 断网演示或本机运行

**只做演示**　5 份完整回放、158 个可检索片段和三个评测页面都在同一文件内。下载 [ZIP](https://eason20050822.github.io/deepresearch-agent-studio/standalone/DeepResearch-Studio.zip)，解压并双击 `DeepResearch-Studio.html`。脚本、字体和数据都在文件内，无需启动服务。打开外部原文链接仍需联网。

**运行自己的课题**　准备 Python 3.10+ 和 Node.js 22.12+（推荐 24），在仓库根目录打开 PowerShell。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_local.ps1
```

首次安装需要联网。脚本打开[本机工作台](http://127.0.0.1:5173/?local=1#/studio)，默认无需 GPU 或密钥。试试「人工审批大纲」，修改子问题、批准，再核对调用树里的输入。按 **Ctrl+C** 关闭服务。

| 模式 | 能做什么 | 数据去向 |
| --- | --- | --- |
| Pages / 单文件 | 回放五个已录制课题、暂停审批、查段落、导出 Markdown 和评测 JSON | 浏览器内计算，审批大纲只读 |
| 本机离线 | 自拟课题、编辑大纲、执行工具、查看历史 | FastAPI 与 SQLite，默认写入 `var/studio.sqlite3` |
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

## 从问题到证据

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

### 两个独立实验

| 问题 | 实测与边界 | 证据 |
| --- | --- | --- |
| 多搜一次是否就够了？ | 全部 32 份资料首轮可搜。12 题的原问题在四种模式下均未召回目标摘要。定向补查与重搜原题均执行 72 次检索，分别通过 12/12 和 0/12。语料特意保留书目依赖。 | [二跳报告](docs/HOP_ABLATION.md) · [四组记录](backend/eval/hop_results.json) |
| 真模型要付出多少代价？ | 首批 12 题中，闭卷每题 283.17 Token、11.75 秒，研究流程每题 8,156.42 Token、122.90 秒。机器同时运行其他推理作业，两组的资料与调用预算也不同。 | [实测与失败复盘](docs/REAL_LLM_REPORT.md) · [原始输入输出](backend/eval/real_llm_results.json) |
| 补查词要让模型再抄一遍吗？ | 复测同一批题，原 Harness 4/12，宿主直发 11/12。两者首轮检索与评审一致，后者少 17 次请求，总用量仅少 37 Token。这是看过失败后的同题诊断。 | [复测协议](docs/REAL_LLM_PROTOCOL.md) · [三组原始记录](backend/eval/real_refine_control.json) |

[![H01 从项目书目到论文摘要的证据链](docs/assets/hop.png)](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=hop&case=H01)

## 构建与复现

仅生成离线文件时，在仓库根目录运行以下命令。产物位于 `standalone/DeepResearch-Studio.html`，可单独复制。构建过程不改写常规 Pages 的 `frontend/dist`。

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
python -m scripts.export_demo --check
cd frontend
npm ci
npm run typecheck
npm run build
npm run build:offline
npx playwright install --only-shell chromium
npm run test:e2e
npm run test:offline
```

真模型的 `--check` 只读复核归档回包。需要重新推理时，按[本地权重和启动协议](docs/REAL_LLM_PROTOCOL.md)运行 `--run`。

Linux 首次安装 Chromium 可加 `--with-deps`。`--check` 复跑后对照已有结果，不改写快照。另存实验可用 `python -m backend.eval.run_benchmark --output-root .local/retest`。推送 `main` 后，[Pages 工作流](.github/workflows/deploy-pages.yml)验证常规站点和断网单文件，发布网页与仅含 HTML 的 ZIP。

</details>

[3 天零基础手册](docs/STUDY_PLAN_3DAYS.md) · [完整架构与源码导读](docs/ARCHITECTURE_AND_WALKTHROUGH.md) · [3 套 STAR 简历与 27 道面试题](docs/INTERVIEW_PLAYBOOK.md) · [MIT 许可](LICENSE)

## AI Agent 全栈作品集矩阵

| 项目 | 可以现场验证的问题 | GitHub | 在线 Pages |
| --- | --- | --- | --- |
| **DeepResearch-Studio** | 有引用的报告为什么仍会答错？追查年份缺口与拒答。 | [源码](https://github.com/eason20050822/deepresearch-agent-studio) | [研究工作台](https://eason20050822.github.io/deepresearch-agent-studio/) |
| **RepoPilot-Agent** | 补丁引入回归后，如何撤销并重新定位？ | [源码](https://github.com/eason20050822/repopilot-coding-agent) | [修复案例 034](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3) |
| **DataOps-GuardAgent** | 实付额上升，净 GMV 为什么下降？检查只读 SQL 和下钻证据。 | [源码](https://github.com/eason20050822/dataops-guard-agent) | [智能问数](https://eason20050822.github.io/dataops-guard-agent/#/ask) |
| **AgentKernel-OS** | 进程崩溃后，如何从检查点恢复并比较两条执行分支？ | [源码](https://github.com/eason20050822/agentkernel-os) | [时间旅行](https://eason20050822.github.io/agentkernel-os/#/fork) |
