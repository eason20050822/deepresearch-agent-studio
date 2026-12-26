# DeepResearch Studio

[在线研究工作台](https://eason20050822.github.io/deepresearch-agent-studio/) · [运行轨迹](https://eason20050822.github.io/deepresearch-agent-studio/#/trace) · [评测实验室](https://eason20050822.github.io/deepresearch-agent-studio/#/eval) · [知识库与工具](https://eason20050822.github.io/deepresearch-agent-studio/#/knowledge)

用纯 Python 手写状态机，把研究问题拆成并行任务。每条结论能回到实际检索过的段落，每次补查都能看到触发原因。浏览器可以回放完整流程，本机无需 GPU、API Key 或云服务器就能跑自定义课题。

[![工作台实机截图。四个并行分支汇入证据核查，补查一轮后生成有来源角标的研究报告](docs/assets/studio.png)](https://eason20050822.github.io/deepresearch-agent-studio/)

## 先看一个会答错的问题

[评测题 A04](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?case=A04) 要求给出比亚迪 **2032 年**的实际销量。Single-ReAct 找到三条可追溯的引文，但它们描述的是 **2025 年**。切换到 Multi-Agent，可以对照核查器如何指出年份缺口，最终保留“证据不足”的判断。

还可以在一分钟里做三件事。

1. 打开[研究工作台](https://eason20050822.github.io/deepresearch-agent-studio/)，点击「回放研究过程」。点 Critic 查看首次遗漏的“上下文压缩”，再看补查分支 `r1_1` 的工具输入、返回片段和二次审核。
2. 选择「推理芯片」。报告复算了两款芯片的容量差 64 GB、带宽差 1.37 TB/s。点击相邻角标，核对数值、方向和单位，或导出 Markdown。
3. 在[检索与消融](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=diagnostics)切换 Top 1、3、5。点击 M10 的漏检记录，用原题比较 BM25、向量、RRF 和重排。再打开 [M10 成稿](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?case=M10&arch=multi)，看拆题后找回的目标段落排在第几条。

公开站点提供五份真实离线运行记录。播放速度仅改变阅读节奏，瀑布图保留实测毫秒值。知识库检索在浏览器内计算。修改大纲、新建任务和远程模型调用需要本机后端。

## 一键启动

准备 Python 3.10+、Node.js 22.12+（推荐 24）与 npm。Windows PowerShell 在仓库根目录运行以下命令。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_local.ps1
```

脚本首次联网安装项目内的 Python 环境和锁定的前端依赖，随后打开[本机工作台](http://127.0.0.1:5173/?local=1#/studio)。以后依赖文件未变即可离线启动。按 **Ctrl+C** 关闭两端服务。

- `-NoBrowser` 只启动服务。接口说明见 [FastAPI 文档](http://127.0.0.1:8000/docs)。
- `-SmokeTest` 用内存数据库发起一次离线任务，验收报告、SSE 和引用后退出。
- `-SkipInstall` 直接使用已有依赖。若提示端口占用，请先关闭旧实例。脚本不会终止其他进程。

<details>
<summary>macOS / Linux 或手动安装</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
python -m scripts.serve
```

也可以分两个终端运行 `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000` 和 `npm --prefix frontend run dev`。访问带 `?local=1` 的本机地址即可进入离线模式。单独打开根路径默认展示静态回放。
</details>

### 运行模式与数据边界

| 模式 | 在哪里执行 | 可验证的行为 |
| --- | --- | --- |
| 静态回放 | 浏览器 | 逐事件回放、只读审批、导出报告、查看评测和检索对比 |
| 本机离线 | FastAPI + Python 规则引擎 | 自拟问题、修改依赖和优先级、批准或取消、真实工具调用、SQLite 历史 |
| 真实 API | 同一状态机 + 兼容接口 | 模型提出计划、检索动作、复核建议和写作顺序，宿主校验结构、工具权限和证据 |

第一次本机运行可以打开「人工审批大纲」，添加或删除子问题，批准后在调用树核对实际执行的参数。进入「API 设置」并点「检查连接」即可读写偏好，离线支持“最新优先”和“权威优先”。

真实模型可在本机设置中填写 **Base URL、模型、API Key**，也可将 [`.env.example`](.env.example) 复制为根目录 `.env` 后填入同一供应商的配置。Base URL 填到版本路径，客户端自行拼接 `/chat/completions`。模型需能返回 JSON 对象。使用本机 Ollama 时可填 `http://127.0.0.1:11434/v1` 和已安装的模型名，然后选择「真实 API」。

- 工作台默认选择本机离线引擎。HTTP 请求省略模式时采用服务端配置，`auto` 有密钥才调用模型，免密本地模型须显式选择 `real`。真实接口失败会留下错误事件。
- 仅在页面填写密钥时，目标为 `https://api.openai.com/v1`。其他网关请先填地址和模型。切换地址会清除旧临时密钥。远程接口要求 HTTPS，真实模型会收到问题、偏好及相应证据，可能计费。费用单价默认为 0，可按供应商账单配置。
- 联网补查独立开关默认关闭。打开时，有 `TAVILY_API_KEY` 使用 Tavily，否则尝试 DuckDuckGo。遇到验证页、授权失败或限流（HTTP 202、401、403、429），本次研究停止新的联网尝试，改用本地 BM25。外部结果是检索摘要，需要复核原网页。
- 本机服务面向单用户和单进程。任务、轨迹、偏好和结论写入 `var/studio.sqlite3`，进程环境变量 `STUDIO_DB` 可覆盖路径。密钥不进入任务快照，普通研究内容仍会持久化。请仅绑定回环地址，避免录入敏感材料。

## 设计与实现

```mermaid
flowchart LR
    Plan["Planner 拆题"] --> Gate{"需要审批？"}
    Gate -->|是| Human["编辑并批准"]
    Gate -->|否| Work["Researcher 分层并发"]
    Human --> Work
    Work --> Check["Critic 逐条核验"]
    Check -->|缺证且还有预算| Refine["定向补查"]
    Refine --> Work
    Check -->|通过或触发上限| Write["Writer 绑定角标"]
    Write --> Report["报告 / 冲突 / 拒答"]
    Work -.-> Tools["检索、联网、计算、记忆"]
    Check -.-> Events["SQLite 事件序列"]
    Write -.-> Events
    Events -->|SSE| UI["React 控制台"]
```

| 读代码的入口 | 关键设计 |
| --- | --- |
| [状态机](backend/core/engine.py) · [契约](backend/models.py) | 子任务依赖图必须无环。同批 `asyncio.gather` 并行，实时记录各分支观察，按计划顺序合并证据。失败后取消同批剩余任务。外层补查默认最多两轮，重复缺口且没有新证据时提前结束。 |
| [Researcher](backend/core/researcher.py) · [Critic](backend/core/critic.py) · [Writer](backend/core/writer.py) | 每个研究者最多执行三次工具动作。按当前任务已取回的片段核验原句，检查主体、年份及结构化测量冲突。保留有据的原句和经复算的差值。 |
| [混合检索](backend/rag/index.py) · [浏览器实现](frontend/src/lib/search.ts) | 50 篇带公开来源的中文研究卡，另有 4 条显式标记的模拟冲突样本，共 158 个段落片段。字符二元组、TF-IDF 与同义概念余弦，双路 RRF 融合后按覆盖率和来源权重重排。 |
| [工具注册](backend/tools/registry.py) · [计算器](backend/tools/calc.py) | Pydantic 参数校验、超时、指数退避、熔断与半开探测。本机 `GET /api/mcp/tools` 导出 MCP 风格工具描述。计算器只解释白名单 AST 算术节点。 |
| [上下文窗口](backend/core/context.py) · [事件树](backend/observability/trace.py) | 压缩可见观察历史，单独保留原始证据。用 `ContextVar` 保持并发 Span 父子关系。轨迹记录动作摘要和可检查的输入输出。 |
| [FastAPI](backend/main.py) · [前端流处理](frontend/src/lib/transport.ts) | `POST /api/runs` 返回任务 ID，`GET /api/runs/{trace_id}/events` 支持按序号续传。先发布来源再分段发送核验后的 Markdown。页面与静态回放共用事件归并逻辑。 |

四个工具分别是 `hybrid_kb_search`、`web_search_mock_or_live`、`python_safe_calc` 和 `memory_read_write`。描述端点只实现工具发现所需的 JSON Schema，未提供完整的 MCP JSON-RPC 会话。工具在本机进程中执行，限权和超时不能替代操作系统级沙箱。

## 离线评测结果

[![实测评测实验室，包含分层完成率、能力雷达图和七项指标原始分母](docs/assets/eval.png)](https://eason20050822.github.io/deepresearch-agent-studio/#/eval)

固定题集分为基础、多跳、对抗与故障各 10 题。三组主实验共执行 90 次任务，另有 30 次关闭补查的配对实验。[逐题 JSON](backend/eval/results.json) 和[完整评测报告](docs/EVAL_REPORT.md)保留原始分母、故障注入与失败案例。

| 架构 | 通过题数 | 标注事实 | 有效角标 | 拒答与冲突 | 故障恢复 | 平均耗时 | 平均估算 Token |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline-Direct | 4/30 | 9/49 | — | 0/6 | — | 0.84 ms | 188.2 |
| Single-ReAct | 22/30 | 46/49 | 78/78 | 1/6 | 4/4 | 18.12 ms | 1,668.6 |
| DeepResearch-MultiAgent | 30/30 | 49/49 | 204/204 | 6/6 | 4/4 | 32.92 ms | 8,137.3 |

完整流程较单智能体多通过 8 题，平均估算 Token 约为其 4.88 倍。单独关闭补查后，完整流程的通过数保持 30/30，工具调用由 222 次降至 208 次。两组检索架构都通过了 4 道故障注入题，不能将恢复率归功于多角色设计。

**通过的题目里仍有改进空间。** 按题对标注段落去重，共有 38 个目标。多智能体成稿的完整来源表覆盖 38 个，只看每份报告的前两条来源时覆盖 36 个。M01 和 M10 的一个关键段落都排到了第 3 条。该诊断检查证据位置，摘要本身有没有把事实讲清楚还要单独看。

**如何解释这些数字**　Direct 使用有限的闭卷规则，三组都采用确定性离线决策。标注事实按词组命中计，角标按出现次数核验，横线表示没有相应分母。测试题和语料一同公开，结果用于版本回归。它们不能代表商业模型能力、开放域准确率或生产延迟。真实接口路径用本机模拟网关验证，未计入任何付费模型成绩。

## 复现和发布

以下命令在已经安装依赖并激活虚拟环境的仓库根目录运行。Windows 下也可以将 `python` 替换为 `.\.venv\Scripts\python.exe`。

```bash
python -m pytest -q
python -m backend.eval.run_benchmark --check
python -m scripts.export_demo --check
npm --prefix frontend run typecheck
npm --prefix frontend run build
cd frontend
npx playwright install --only-shell chromium
npm run test:e2e
```

浏览器测试会独占 4173、8000 端口，请先退出开发服务。Linux 首次运行 Playwright 可在安装命令加 `--with-deps`。离线基准的 `--check` 会逐题对照结果，忽略机器和耗时差异。使用 `--output-root .local/retest` 可生成独立副本。`scripts.export_demo --check` 还会检查调用树，重跑五个范例，对照计划、分支动作、压缩记录、核查结果与研报，不会覆盖已有文件。

修改语料或引擎后，运行 `python -m backend.eval.run_benchmark` 更新评测，再用 `python -m scripts.export_demo` 重录五个范例。两条命令只使用隔离的内存库。推送到 `main` 后，[Pages 工作流](.github/workflows/deploy-pages.yml) 先复测再发布 `frontend/dist`。在自己的仓库部署时，将 **Settings → Pages → Source** 设为 **GitHub Actions**。

## 深入阅读

- [一天读懂架构与代码](docs/ARCHITECTURE_AND_WALKTHROUGH.md) 从第一个研究问题一路跟到 SQLite、SSE 与前端。
- [评测报告与失败复盘](docs/EVAL_REPORT.md) 对照三组架构，检查每道题、原题召回、成稿引用顺序和补查消融。
- [实习面试手册](docs/INTERVIEW_PLAYBOOK.md) 提供 90 秒现场演示、三套 STAR 项目描述与 25 道追问。
