# 一天读懂 DeepResearch Studio

本篇沿普通研究工作台的四角色流程讲解。要看新增的逐句审校，可先读[声明图与反证检索](CLAIM_AUDIT.md)，再用[冻结盲测报告](BLIND_V3_REPORT.md)对照真实模型的输入、初稿与最终裁决。

从一道题开始。打开「研究工作台」，选择「多智能体架构」。

> 多智能体深度研究如何分工？比较并行检索、引用溯源与上下文压缩的作用。

先猜一下。题目明明写了「上下文压缩」，为什么系统还会回来补查一次？今天就沿着这条线索读代码。读到最后，你应该能拿着一条 `trace_id` 找到第一次遗漏的原因、补查的证据，以及研报里指向它的角标。

| 时间 | 动手做什么 | 读完应该能解释什么 |
| --- | --- | --- |
| 09:00–10:00 | 跑通一次界面和一次 Python 脚本 | 浏览器、后端、数据库各自做了什么 |
| 10:00–11:30 | 给引擎下断点，手动改一次计划 | 哪些任务并发，何时等待人，何时停止补查 |
| 11:30–12:00 | 从研报角标反查段落 | 召回、采用和引用之间差了哪两道检查 |
| 13:00–14:30 | 对同一个词试四种检索，手算 RRF | 高分片段为何仍可能被丢弃 |
| 14:30–15:30 | 缩小观察窗口，跟一次工具重试 | 上下文、账单、历史记录有什么区别 |
| 15:30–16:30 | 用 HTTP 发题，断开再接收事件 | 进度条、调用树和报告正文分别来自哪里 |
| 16:30–17:30 | 跑对照评测，拆一条失败样例 | 哪些结论有数据支持，哪些还需要实验 |

## 1　先跑起来，认清三个入口

以下命令都在**项目根目录**的 PowerShell 里运行。看到 `backend`、`frontend`、`requirements.txt` 就说明位置对了。可用 `powershell -ExecutionPolicy Bypass -File .\start_local.ps1` 启动本机两端。想逐个进程调试，也可以手动启动，二选一即可。

**终端 A 运行 Python 后端。** 已有可用的 `.venv` 且装好依赖时，只需最后一行。第一行使用 Python 3.10 或更新版本。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

**终端 B 运行前端。** 需要 Node.js 和 npm。依赖装好后可直接运行第二行。

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

1. 打开[本机工作台](http://127.0.0.1:5173/?local=1#/studio)，确认选择「本机离线」。第一次练习关闭人工审批与联网搜索，选择开头的题，点击「开始研究」。刚打开页面时显示的样例和你新建的任务可以通过运行记录区分。
2. 进入「运行轨迹」，找到第一次 Critic 核查，留意输出中的 `feedback`。回到报告，点一个引用编号，找到对应标题、段落和原文。
3. 打开[后端健康检查](http://127.0.0.1:8000/api/health)核对 `ok`，在[交互接口文档](http://127.0.0.1:8000/docs)查看请求和返回格式。只想研究 Python 时可以省掉终端 B。

| 工作台模式 | 题目由谁处理 | 适合做的实验 |
| --- | --- | --- |
| 静态回放 | 浏览器读取 [导出脚本](../scripts/export_demo.py) 录下的离线运行。知识库也能在浏览器中独立检索 | 在 GitHub Pages 查看五个范例、暂停大纲、回看证据和评测 |
| 本机离线 | 本机 FastAPI 执行完整引擎，角色使用 Python 规则产生结构化决策 | 自拟问题、改计划、调断点、无密钥复测 |
| 真实 API | 同一个引擎把角色决策交给配置好的兼容模型服务 | 对比决策差异、响应时间和费用。问题及相应上下文可能传给服务商 |

模型和网页检索各有开关。要确保本次研究只用本地资料，显式选 `mode="offline"` 且 `web=False`。点击公开站的回放不会在服务器上创建 Python 任务。

### 整个项目怎样连起来

```mermaid
flowchart TB
    UI["React 工作台"] -->|"提交、审批、取消"| API["FastAPI · main.py"]
    API --> Manager["RunManager · 任务调度"]
    Manager --> Engine["ResearchEngine · 状态机"]
    Engine --> Actors["规划、检索、审查、写作"]
    Actors --> Session["Session · 研究会话"]
    Session --> LLM["LLMClient · 模型适配"]
    Session --> Tools["ToolRegistry · 工具调用"]
    Tools --> Index["HybridIndex · 本地索引"]
    Tools --> Other["计算器 / 可选网页搜索"]
    Session --> Trace["TraceRecorder · 记录事件"]
    Trace --> DB[("SQLite · 本地存储")]
    Session -->|"保存快照"| DB
    Tools -->|"记忆读写"| DB
    DB -->|"按序号读取"| API
    API -->|"SSE 进度与正文"| UI
    Demo["静态样例 JSON"] -->|"回放"| UI
```

初读先认四个对象。`RunRequest` 装用户输入，`Run` 装可公开的进度和结果，`Session` 装运行时还要用的工具、证据和模型连接，`Repository` 把要留下的内容写到 SQLite。前两个类在 [backend/models.py](../backend/models.py)，后两个在 [core/session.py](../backend/core/session.py) 和 [storage/repository.py](../backend/storage/repository.py)。这样浏览器只拿到公开快照，临时连接参数留在本次会话。

`models.py` 里大量使用 Pydantic。可把 `Contract` 看作一份字段约定，`Field` 指定允许的长度、范围等条件，`model_validate` 把外部数据检查并转换成对象，`model_dump` 再把对象转成字典。例如 `RunRequest.question` 长度须为 2～320，拼错字段或把题目留空都会在开始研究前被拦截。

遇到 `from backend.storage import Repository`，可以先点开 [storage/__init__.py](../backend/storage/__init__.py)。它从 `repository.py` 导入这个类，再把它作为包的公共入口。[rag](../backend/rag/__init__.py)、[llm](../backend/llm/__init__.py)、[observability](../backend/observability/__init__.py) 也这样导出常用类和函数。[backend](../backend/__init__.py) 定义服务版本号，[core](../backend/core/__init__.py)、[tools](../backend/tools/__init__.py)、[eval](../backend/eval/__init__.py) 的初始化文件只说明模块用途。

## 2　去掉浏览器，用一段 Python 看清执行顺序

在另一个 PowerShell 窗口复制整个代码块。这段代码把数据库建在内存中，退出即释放，工作台的历史记录不会变化。[backend/examples.py](../backend/examples.py) 的 `EXAMPLES` 里，每个元素依次存着样例 ID、标题、问题，`[0][2]` 取第一道题的正文。

```powershell
@'
import asyncio
from backend.core.engine import ResearchEngine
from backend.examples import EXAMPLES
from backend.models import RunRequest
from backend.storage import Repository

db = Repository(":memory:")
try:
    request = RunRequest(question=EXAMPLES[0][2], mode="offline",
                         web=False, context_budget=760)
    engine = ResearchEngine(db)
    result = asyncio.run(engine.run(request, raise_errors=True))
    for event in db.events(result.trace_id):
        data = event["data"]
        if event["kind"] == "state":
            print(event["seq"], data["state"])
        elif event["kind"] == "batch":
            print("  tasks", data["tasks"])
        elif event["kind"] == "review":
            print("  review", data["passed"], [f["query"] for f in data["feedback"]])
    print(result.outcome, [(c.number, c.chunk_id) for c in result.citations])
finally:
    db.close()
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

`async def` 定义可暂停的函数。`asyncio.run` 启动事件循环，运行最外层任务。内部碰到 `await` 等待尚未完成的操作时，事件循环可以切去处理别的任务。`raise_errors=True` 方便调试时直接看到异常栈。`finally` 确保退出时关闭数据库。脚本的 760 对齐静态样例的观察预算，工作台直接请求时采用 `RunRequest` 默认的 1800，所以压缩次数可能不同。

**跟这道题核对四个现象。** 以下是用上面脚本观察到的过程，语料或策略改动后以你打印的事件为准。只比对任务和证据，跳过具体时间、序号与角标顺序。

1. `q1` 到 `q4` 同批执行，分别关注多智能体、深度研究、并行检索和引用溯源。离线规划器只取前四个主题单独展开，所以「上下文压缩」没有独立分支。
2. `q5` 等前四个任务完成再交叉核对。这里有一个容易看漏的细节。`q5` 的检索结果里已经有 `agent-05:p1:c1`，但提交的候选论点只用了 `agent-03:p1:c1` 和 `agent-05:p3:c1`。同一篇资料的第 3 段无法代替第 1 段的直接说明。
3. 首次 `review` 显示 `False`，反馈中有「上下文压缩」。随后出现 `REFINING` 和新任务 `r1_1`。这条子问题来自审查反馈。
4. `r1_1` 这次选中了 `agent-05:p1:c1`，再审通过，结果为 `answered`。从打印的引用里找到这个 ID，回到 [agents.json](../backend/data/agents.json) 搜 `agent-05`，读第一段。这个例子说明补查也能改变已召回材料的取舍。第 8 节会用原始事件验证这一点。

### 第一次打断点，按这个顺序读

可把上面 `@'` 和 `'@` 之间的 Python 保存到根目录下自己的临时脚本，编辑器选择 `.venv\Scripts\python.exe` 解释器。进入 [core/engine.py](../backend/core/engine.py)，在下列函数内部的第一条可执行语句或指定语句下断点。点「继续」进入下一处，避免逐行跟进 Python 标准库。

| 断点 | 观察变量 | 为什么值得停下来 |
| --- | --- | --- |
| `ResearchEngine.prepare` 返回前 | `session.run.state`、`session.run.trace_id` | 初始状态已保存，尚未请求模型 |
| `_plan` 中 `run.plan = await …` 的下一行 | `run.plan.tasks[-1].depends_on` | 核对最后一个任务在等哪些任务 |
| `_research` 中 `layer = ready_tasks(…)` 的下一行 | `completed`、`[t.id for t in layer]` | 同一个断点会命中多次，记录每批任务 |
| `_loop` 中 `review = await …` 的下一行 | `review.feedback`、`session.claims`、`session.evidence.keys()` | 找出哪些片段检索到了却没形成候选论点 |
| `_write` 中 `await self.writer.write(…)` 的下一行 | `run.outcome`、`run.citations`、`run.report` | 此时报告已生成，正文事件尚未开始发送 |

脚本调用 `run → prepare → execute`。HTTP 先调用 `prepare`，再把 `execute` 交给后台协程。两条路径从 `execute` 开始共享 `_plan → _loop → _write`，所以一次调试就能读懂两种入口。

## 3　先画两张图，理解等待、并发和回头补查

### 第一张图跟踪一整次研究

[core/state.py](../backend/core/state.py) 的 `EDGES` 列出正常的合法边。`transition` 检查目标状态、审批标志和终态，再修改 `run.state`。引擎的 `_advance` 接着保存快照、发出 `state` 事件。图中把所有非终态都可进入 `FAILED` 的公共规则合并到一行。

```mermaid
stateDiagram-v2
    [*] --> Running
    state "运行中" as Running {
        [*] --> IDLE
        IDLE --> PLANNING
        PLANNING --> RESEARCHING : 无需审批或审批通过
        RESEARCHING --> CRITIC_REVIEW : 本轮任务全部完成
        CRITIC_REVIEW --> REFINING : 有新查询且仍有次数
        REFINING --> RESEARCHING : 执行补查计划
        CRITIC_REVIEW --> SYNTHESIZING : 审查通过或停止补查
    }
    SYNTHESIZING --> COMPLETED : 写完报告
    Running --> FAILED : 异常、取消或审批超时
    COMPLETED --> [*]
    FAILED --> [*]
```

`Running` 只用于图上分组。程序里有八个 `State` 值，人工审批期间仍是 `PLANNING`，同时 `awaiting_approval=True`。`COMPLETED` 表示流程跑完，答案质量要继续看 `outcome` 和证据。`answered` 表示作答，`partial` 表示仍有缺口，`conflict` 保留分歧，`abstained` 表示证据不足而拒答。运行失败则是 `FAILED / failed`。

### 第二张图只跟踪一次计划

```mermaid
flowchart LR
    A["q1 多智能体"] --> E["q5 交叉核对"]
    B["q2 深度研究"] --> E
    C["q3 并行检索"] --> E
    D["q4 引用溯源"] --> E
```

每条箭头都表示后者要等待前者。这张依赖图必须无环，称为有向无环图（DAG）。外层研究可以回到 `RESEARCHING`，因为每次补查都提交一张新的小计划。

- **计划生成。** [core/intent.py](../backend/core/intent.py) 的 `facets` 从问题和文档关键词中找主题。[core/planner.py](../backend/core/planner.py) 的 `draft_plan` 给出离线草案，`PlannerAgent.plan` 校验初稿有 3～6 个子任务，至少两个没有前置依赖。
- **计划检查。** `Plan.validate_dependencies` 先查重复 ID、重复依赖和悬空依赖，再反复移除已经可以执行的节点。如果仍有节点却一个也取不出来，就存在环。比如 A 等 B、B 等 A，两个都无法开始。
- **分层执行。** `ready_tasks` 只挑前置任务全在 `completed` 中的节点，按 `(priority, id)` 排序，优先级 1 最高。`_research` 为每个节点创建协程任务，用 `asyncio.gather` 等整批结束，按输入顺序合并 `Claim`，按片段 ID 去重。
- **快慢与顺序。** [Session.observe](../backend/core/session.py) 实时发出 `observation`，所以瀑布图能看到哪个分支先返回。分支各自保留当轮观察。整批结束后，`merge_observations` 按计划顺序更新共享窗口，再发出 `context` 或 `compression`。这样在证据相同时，即使 q4 抢先完成，摘要也会保留相同的片段。只依赖 `gather` 的返回顺序，管不到协程内部对共享窗口的提前写入。
- **异常收尾。** 任一分支抛出异常，引擎显式取消仍在运行的兄弟任务，再用 `gather(..., return_exceptions=True)` 等它们退出，最后抛回原异常。这样就能避免任务已结束，其他分支还在追加进度。分层等待的代价是同一批中最慢的任务会拖住下一批。

### 亲手暂停一次

在本机离线模式打开「人工审批大纲」再发题。出现 [ApprovalDialog](../frontend/src/studio/ApprovalDialog.tsx) 后，把一个子问题改成「上下文压缩保留哪些证据？」，检查依赖，再点「批准执行」。从 `plan` 对比 `approved`，确认后续 `batch` 使用编辑后的 ID。也可以在批准前试出一对互相依赖的节点，观察界面的校验提示。

从服务端看，[backend/service.py](../backend/service.py) 的 `RunManager.submit` 为这次任务创建一个 `Future[Plan]`，可理解成只能填写一次的结果。引擎在 `_plan` 里等待它，其他研究仍能执行。`POST /api/runs/{trace_id}/approve` 的请求体直接是 `{"tasks":[…]}`，允许人工缩减至 1 项，最多 6 项。`RunManager.approve` 核实任务确实在等，再用 `set_result(plan)` 唤醒引擎。非法依赖返回 422，重复批准返回 409，默认等待上限为 30 分钟。

## 4　跟着一条证据走过四个角色

角色是有不同职责的 Python 类，同一进程内协作。它们共用 `Session.ask`，但输入、可选动作和输出校验不同。Planner 交出 `Plan` 后，沿下面的链条读。

```text
Subtask → 工具返回 Hit → Researcher 提交 Claim
        → Critic 给出 Review → Writer 生成 Citation 和 Markdown
```

**第一关，候选论点从哪里来？** [core/researcher.py](../backend/core/researcher.py) 的 `ResearcherAgent.research` 实现 ReAct。每一步把当前问题、依赖片段 ID、已用工具和局部观察交给模型。`Decision` 规定可选动作。请求工具时先记录 `thought` 的简短动作说明，再调用工具，然后用 `observation` 记录命中 ID。说明是程序公开的操作摘要。每个子问题最多执行 3 步决策，提前选择 `finish` 就结束，达到上限会按规则筛选已收集的片段。

`collected` 只保存本分支真正取到的 `Hit`。模型选择一个不存在的 ID 会被过滤。构造 `Claim` 时用片段原文及对应的 `chunk_id`、`task_id`，来源网址和日期来自资料元数据。这个设计把「选择哪些证据」与「谁有权填写证据内容」分开。

**第二关，原句能否回答问题？** 在 [core/critic.py](../backend/core/critic.py) 依次看下列函数。

1. `is_grounded` 核对 ID，要求论点对应同一片段全文或完整原句。把一个真实数字改掉，即使保留原编号，也无法通过这道检查。
2. `check_evidence` 检查主题相关性、比较题的独立来源与缺失条件。`missing_entities` 寻找未覆盖的实体，[core/scope.py](../backend/core/scope.py) 的 `scope_gaps` 对部分定量问题核对主体、地区和期间。举例来说，某车企全球交付量加上中国行业总销量，仍推不出这家车企在中国的销量。
3. `detect_conflicts` 按 `(subject, metric, scope, unit)` 对结构化测量分组。打开 [conflicts.json](../backend/data/conflicts.json)，找到虚构的星浦芯片 B2。在同一测试口径下，一份记录为 840 token/s，另一份为 620 token/s。报告应并列给出两份记录，指出需要复核。这里依赖预先标注的测量字段，自由文本中的所有矛盾还无法自动识别。
4. `CriticAgent.review` 允许模型剔除片段或提出补查请求。`Review.passed` 要求有可采用证据或经过复算的纯算式，并且没有任何反馈。反馈类别有 `gap`、`unsupported`、`conflict` 和 `tool_failure`。

**换一个问法验收。** 先查“特斯拉 2025 年 Q4 交付了多少辆汽车？”，再把 Q4 换成 Q3。看 [期间和指标回归测试](../tests/test_scope.py)。`normalize_periods` 把 Q4 转为第四季度，`focused_hits` 在有对应段落时排除年度记录。第三季度没有对应材料，`scope_gaps` 会指出缺口。类似地，要求实际统计时不能直接交付预测数，比较显存时也不能拿 TB/s 代替 GB。

对定量问题和带有英文专名的问题，`focused_hits` 还会比较文档各自覆盖的主题集合。例如一份材料仅谈“预训练”，另一份同时解释“预训练”和“AlphaQubit”，优先保留后者。两份材料各有独占主题时都保留。明确要求多个独立来源时跳过这一步。这个启发式可能误删背景，原始检索记录仍在 Trace 中，可以逐项复核。

**要不要再查一次？** 回到 `ResearchEngine._loop`。审查通过或达到 `max_reflections` 就交给 Writer。默认最多补查 2 轮，允许 0～3 轮。其余情况下，按顺序去重非空反馈查询，取前 3 条生成新子任务。无查询，或相邻两轮的查询序列和已取得的证据 ID 集合都相同，就提前结束。第一个补查任务叫 `r1_1`。试把脚本中 `RunRequest` 的参数加上 `max_reflections=0`，比较第一次 `review` 后的状态与报告局限。这道题关闭反思后实测直接进入 `SYNTHESIZING`，结果为 `partial`。

**第三关，报告怎样绑定出处？** [core/writer.py](../backend/core/writer.py) 的 `WriterAgent.write` 从审查接受的证据中选材，遇到冲突则列出争议记录。`Outline` 可以建议顺序，程序只保留已知 ID，并给 `Citation.number` 从 1 编号。

离线时，`_ordered` 结合整段相关性和首句提到的研究主题排序。同分先看原文中靠前的段落。每篇文献先取一段，再列出其他已核验段落，减少前两条来源都在重复同一份材料的情况。用户偏好只调整展示顺序。

`_statement` 先核对模型为摘要或结论指定的每个片段 ID，再把相应原文按句号、叹号和问号拆句。经过同样的文本清理后，候选句必须能在**每个所引片段**中找到完全一致的整句。即使只插入一个「不」字，观点也可能反转，因此整句匹配失败就舍弃这条建议，由 `_body` 用原文摘录等方式生成报告。

后端先发 `sources`，再把已经生成的正文按每段最多 84 个 Python 字符发成 `report_delta`。因此看到第一个角标时就能点开，显示的打字效果来自报告分段传输。

**再试一次有数字的比较。** 把脚本中的 `EXAMPLES[0][2]` 改成 `EXAMPLES[2][2]`，或者在工作台选「推理芯片」。对照 [chips.json](../backend/data/chips.json) 的 `chip-02:p1:c1` 和 `chip-03:p1:c1`。Critic 分开检查不同主体，Writer 模块的 `_compare` 再找同一指标、口径和单位下的两条测量。双方名称必须出现在问题里，原文还要能核对名称、数值和单位。满足条件且无冲突时，`python_safe_calc` 复算差值，`calculation` 事件附双方片段 ID。本例可复算 `256 − 192 = 64 GB` 和 `7.37 − 6 = 1.37 TB/s`，两个数值只描述这两项规格，不能直接推出整机推理速度。

**留一道自测。** `agent-05:p1:c1` 和 `[4]` 哪个可以跨报告寻找同一片段？前者以资料版本不变为前提，含文档 ID、段落号和切片号。后者只在本次报告的 `citations` 列表中有意义。角标定位到本地研究卡的段落，核对原始发表内容还需要打开来源链接。

## 5　手算一次 RAG 检索

RAG 是「先检索，再用资料回答」。把问题换成短查询 `vector BM25`，在「知识库与工具」比较四列，或直接运行下面的代码。

```powershell
@'
from backend.rag import HybridIndex

index = HybridIndex()
for mode in ("bm25", "vector", "rrf", "hybrid"):
    print(mode)
    for hit in index.search("vector BM25", top_k=2, mode=mode):
        print(hit.chunk_id, hit.ranks, round(hit.score, 6))
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

### 索引怎样把一篇文章变成可比的数字

1. [rag/index.py](../backend/rag/index.py) 的 `_load_documents` 读取 [backend/data](../backend/data) 下的 JSON。`_chunks` 逐段交给 [rag/text.py](../backend/rag/text.py) 的 `split_paragraph`，默认每片最多 220 字符，长段分片时重叠 36 字符，尽量在句末切开。虚构冲突样本通过 `_allowed` 限定，查询里必须提到指定对象。
2. `normalize` 统一字符形式和大小写。`tokenize` 对中文取相邻双字，例如「并行检索」产生「并行、行检、检索」，英文和数字按词处理。`_features` 给标题和关键词中的每个不同词额外计半次，帮助找到省略主题名的后续段落。
3. `_bm25` 奖励词面命中。一个词在资料库里越少见，它的逆文档频率（IDF）通常越高。重复出现会提高分数，但收益逐渐减小，较长片段也会受到长度修正。
4. `_Vectors.project` 给词频开平方再乘 IDF，并为 `CONCEPTS` 里命中的同义概念增加坐标，例如 `vector` 与「向量」。向量归一化后，`cosine` 取点积。这里用的是本地词项和人工同义词构成的向量，理解陌生同义表达的能力有限。把查询改为 `hybrid search`，观察中文「混合检索」如何被召回。

### 两个检索器意见不同怎么办

BM25 与余弦的分数尺度不同。`rrf` 只读各自名次，从第 1 名开始，同一路的重复 ID 只算一次，没上榜就贡献 0。默认常数 `k=60`。

```text
某片段的 RRF = 各路 1 / (60 + 该路名次) 之和
```

上面代码在当前资料库中能找到一组很适合手算的结果。

| 片段 | BM25 名次 | 向量名次 | RRF |
| --- | ---: | ---: | ---: |
| `rag-02:p1:c1` | 1 | 2 | 1/61 + 1/62 ≈ 0.032522 |
| `rag-03:p2:c1` | 2 | 1 | 1/62 + 1/61 ≈ 0.032522 |

这里有两次平局。先看 BM25，两段原始分数相等，排序保留索引中的先后顺序，依次分配第 1、2 名。再看 RRF，两个名次恰好互换，融合分数也相等。换一个假设，若某片段只在一路排第一，它只有 `1/61 ≈ 0.016393`。另一个在两路都排第二的片段能得到 `2/62 ≈ 0.032258`，靠两路一致的支持胜出。

`HybridIndex.search` 在 `hybrid` 模式调用 `_rerank`，用更多信息区分相同名次组合。把代码翻成公式如下。

```text
相关性 = 0.25 × RRF × 61 / 2 + 0.27 × 余弦 + 0.35 × 覆盖率 + 0.13 × 精确命中
最终分 = 相关性 × (0.90 + 0.10 × 来源权重)
```

双路第一的 RRF 为 `2/61`，所以乘 `61/2` 可让这项最高为 1。覆盖率按 IDF 加权，只匹配元数据的词按 0.45 计算。精确命中检查正文是否包含整个查询，或者查询与正文是否同时含有该文档的某个关键词。本例重排后 `rag-03:p2:c1` 居前。分数只用于同一次查询的排序，无法说明某段有多大概率为真。

## 6　工具出错时，先看错误类型

[tools/catalog.py](../backend/tools/catalog.py) 的 `build_registry` 把名称、描述、参数模型、处理器和可选回退函数绑定在一起。[tools/registry.py](../backend/tools/registry.py) 的 `register` 注册，`list_tools` 从同一份参数模型生成 JSON Schema，`call` 记调用轨迹，`_execute` 完成校验、重试与降级。访问 [工具描述接口](http://127.0.0.1:8000/api/mcp/tools) 可以查看 `name`、`description`、`inputSchema`。这里实现了 MCP 风格的工具发现描述，执行走进程内注册表，尚未提供完整的 MCP 通信服务。

| 名称 | 进入哪段代码 | 观察什么 |
| --- | --- | --- |
| `hybrid_kb_search` | `build_registry` 内的 `local` 通过 `asyncio.to_thread` 调索引 | 普通首次搜索用 hybrid，改写或补查时可用 vector，故障可退回 BM25 |
| `web_search_mock_or_live` | [tools/web.py](../backend/tools/web.py) 的 `live_search` | 联网开启且有 Tavily 密钥时用 Tavily，否则联网走 DuckDuckGo。返回搜索摘要。联网关闭时走本地 BM25，远端失败也有本地回退 |
| `python_safe_calc` | [tools/calc.py](../backend/tools/calc.py) 的 `safe_calc` | 解析抽象语法树（AST），逐节点解释允许的数值运算。限制长度、深度、节点数和幂运算规模，拒绝变量、属性和函数调用 |
| `memory_read_write` | `build_registry` 内的 `memory` 调 `Repository.get_memory / put_memory` | 由引擎读取偏好、保存摘要。Researcher 可选动作中没有任意写记忆的权限 |

看见 Web 工具名时，展开输出看 `via`。即使 `web=False`，补查阶段也可能调用这个名称，`local_fallback` 表明实际查的是本地资料。`retry` 表示同一工具尝试恢复，`refine` 表示审查后提出新问题，两者消耗的次数各自独立。

- 参数校验失败返回 `invalid_arguments`，除零等业务错误返回 `domain_error`。重复发送相同输入没有帮助，直接返回。
- 工具执行默认每次限时 5 秒，瞬时异常最多重试两次，退避约 40、80 毫秒。连续 3 次执行失败会打开熔断器，冷却 20 秒，其间跳过主处理器。存在回退函数时，至多再做一次有时限的回退。
- 搜索服务返回 HTTP 202、401、403、429 时，`live_search` 抛出 `ToolUnavailable`，直接熔断到本次研究结束。首次调用记录 `unavailable`，后续调用记录 `circuit_open`，成功回退的来源通道为 `local_fallback`。已在途的其他分支仍可能收到响应。
- 冷却结束允许一次探测。旧请求可能较晚才返回，用 `generation` 判断它能否重置当前熔断器。熔断状态属于本次研究中的单个工具，同批并发分支会共享。`asyncio.wait_for` 用取消来中断等待，不能保证已经提交给线程的工作立即终止。

## 7　分清上下文、证据、记忆和费用

向模型发送的历史可以变短，已经找到的证据还要留给 Critic 核对。下面四项分别解决不同问题。

| 数据 | 保存在哪里 | 由谁读取 |
| --- | --- | --- |
| 当前分支的观察 | `ResearcherAgent.research` 的 `local_window` | 该分支决定下一步动作 |
| 全局观察摘要 | `session.window` | Critic 的 `history`、工作台上下文用量 |
| 本次研究搜到的完整片段 | `session.evidence[chunk_id]` | 审查原句、绑定引用、判断补查是否有新证据 |
| 跨任务偏好和摘要 | SQLite 的 `memory` 表 | 规划前读 `preference`，规划和写作时传入偏好。`answered` 和 `partial` 的报告会按 `research:<trace_id>` 保存开头摘要，可通过 `GET /api/memory` 查看 |

[core/context.py](../backend/core/context.py) 的 `ContextWindow.add` 对观察去重，连同 JSON 字段名、转义与标点估算用量。超出预算时，`_compress` 先从较老的内容开始摘录。`_excerpt` 优先保留带数字的句子，必要时截短。仍超预算就优先保留最近的片段。`Session.observe` 把原文单独存好，再更新共享窗口。

**练习。** 把第 2 节脚本的 `context_budget` 从 760 改成 256，在 `if event["kind"] == "state":` 之前加入同级条件。

```python
        if event["kind"] == "compression":
            print(data["after_tokens"], data["budget"], data["retained_ids"], data["archived"])
```

对照窗口内保留的 ID 和已归档片段总数。`after_tokens` 应在预算内，但累计 `prompt_tokens` 可能远大于这个值。预算只限制单个观察窗口，系统指令、问题、其余输入和多次调用还会另行计量。SQLite 里的旧报告摘要可以供人查阅，当前引擎不会自动把所有旧报告塞进新问题。

[llm/config.py](../backend/llm/config.py) 的 `LLMConfig.from_env` 合并根目录 `.env`、进程环境和单次请求参数。处于 `auto` 时，有密钥就用真实服务，无密钥则走离线。本地回环地址的免密模型可显式选 `real`。切换接口地址会清除继承的旧密钥。

工作台「API 设置」中先点「检查连接」，就能读取并保存研究偏好。可以分别试「最新优先」和「权威优先」，或者留空清除。[Writer 的排序](../backend/core/writer.py)只会调整已核验证据的展示次序。页面改动接口地址时会清掉旧的临时密钥。若只填密钥而不填地址，默认发送到 `https://api.openai.com/v1`。使用其他供应商请先填写地址、模型，再填对应密钥。

[llm/client.py](../backend/llm/client.py) 的 `LLMClient.complete` 在离线时调用角色提供的函数，真实模式请求 `/chat/completions`，两条路径都返回 `Reply`。`Session.ask` 累加输入、输出和费用。服务未提供有效用量时，`estimate_tokens` 按非 ASCII 每字符约 1 token、ASCII 每 4 字符约 1 token 估算。真实模式费用按「输入量 × 输入单价 + 输出量 × 输出单价」除以一百万。单价默认 0，显示零费用时先核对配置和服务商账单。

## 8　沿 API、SQLite 和 SSE 重走同一道题

这次保留本机后端，在新的 PowerShell 窗口提交开头的题。`Get-StudioJson` 显式按 UTF-8 读取返回值，避免旧版 Windows PowerShell 把中文问题读成乱码。`curl.exe` 的 `-N` 选项会立即显示收到的数据。每一帧都可能很长，先找行首的 `id:` 和最后的 `done`。下方几个命令共用变量和函数，请在同一个窗口里执行。

```powershell
function Get-StudioJson([string] $Uri) {
    $response = Invoke-WebRequest -UseBasicParsing -Uri $Uri
    $text = [Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray())
    return ($text | ConvertFrom-Json)
}
$api = 'http://127.0.0.1:8000/api'
$question = (Get-StudioJson "$api/examples")[0].question
$payload = @{
    question = $question
    mode = 'offline'
    web = $false
    hitl = $false
    context_budget = 760
} | ConvertTo-Json
$run = Invoke-RestMethod "$api/runs" -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($payload))
$url = "$api/runs/$($run.trace_id)"
$run.trace_id
curl.exe -sS -N "$url/events"
Get-StudioJson $url | Format-Table state, outcome, reflections
```

第一次看 HTTP 代码时，在 [backend/main.py](../backend/main.py) 搜 `create_app`。Uvicorn 加载文件末尾的 `app`，`lifespan` 创建数据库与 `RunManager`。按下面三段调用关系设置断点。后台研究与读取进度在不同协程里，调试器里需要分别点「继续」。

```text
POST /api/runs
  submit → RunManager.submit → ResearchEngine.prepare → asyncio.create_task
  返回 HTTP 202 和初始 Run，记下 trace_id

后台执行
  ResearchEngine.execute → _plan → _loop → _write
  TraceRecorder.emit / span → Repository.append_event

GET /api/runs/{trace_id}/events
  stream → events → Repository.events → StreamingResponse
  EventSource.onmessage → applyEvent → React 重新渲染
```

### 读一帧，记住三个 ID

下面是第一帧的简化示意。省略了时间、题目和模式等字段。SSE 是服务器向浏览器单向推送的事件流，空行分隔相邻事件，审批与取消另走 POST。

```text
id: 1
data: {"trace_id":"<本次任务ID>","seq":1,"kind":"state","data":{"state":"IDLE"}}

```

- `trace_id` 贯穿整次研究。同一问题再次提交会得到新 ID。
- `seq` 在这次研究内从 1 递增，决定事件顺序，也就是 SSE 的 `id`。
- `data.span_id` 标识一段有起止时间的调用，例如一次检索。`span_start`、`span_end` 用它配对，`parent_id` 指回父调用。最初的状态事件还没有这类调用 ID。

[observability/trace.py](../backend/observability/trace.py) 的 `TraceRecorder.span` 利用 `ContextVar` 在任务上下文中保存当前父节点。并发子任务继承父节点后各自更新，避免互相覆盖。`elapsed_ms` 是相对开始时间，`duration_ms` 是本次调用时长。并行区间会重叠，父区间也包含子区间。查总时长用 `done`，查慢分支看瀑布图，查模型用量看 `usage` 或只汇总 `kind="llm"` 的调用结束事件。

### 断线后为什么不需要重跑

`Repository.append_event` 在短事务里先执行 `BEGIN IMMEDIATE` 再给当前任务分配 `MAX(seq)+1`，`events` 表用 `(trace_id, seq)` 作主键。`runs` 表保存最新公开快照，`memory` 表保存持久键值。事件写入后，SSE 按游标读取。因此即便研究已经结束，稍后订阅也能获得历史。

```powershell
$events = Get-StudioJson "$url/trace"
$events | Where-Object { $_.kind -in 'batch','review','refine','done' } | Format-Table seq, kind, data
$parts = $events | Where-Object kind -eq 'report_delta' | ForEach-Object { $_.data.text }
($parts -join '') -ceq (Get-StudioJson $url).report
$cursor = ($events | Where-Object kind -eq 'sources' | Select-Object -First 1).seq
curl.exe -sS -N "$url/events?after=$cursor"
```

`-ceq` 比较拼接后的正文和最终报告，正常应显示 `True`。第二次接收从 `sources` **之后**开始。服务器取 `after` 与请求头 `Last-Event-ID` 中较大的值，仅返回比它大的序号。想只看 JSON，可查 `GET /api/runs/{trace_id}/trace?after=1`。关闭浏览器仅会中断订阅，主动停止研究通过 `POST /api/runs/{trace_id}/cancel`。

### 用事件复核第 2 节的发现

跟踪 `agent-05:p1:c1`。`observation` 表示工具曾取到它，角色的 `span_end` 输出显示提交了哪些论点，`review` 记录审核结论。

```powershell
$target = 'agent-05:p1:c1'
foreach ($entry in $events) {
    $d = $entry.data
    if ($entry.kind -eq 'observation' -and $d.chunk_ids -contains $target) {
        "found by $($d.task_id)"
    } elseif ($entry.kind -eq 'span_end' -and $d.kind -eq 'agent' -and $d.agent -eq 'Researcher') {
        "selected by $($d.inputs.id) = $($d.output.chunk_id -contains $target)"
    } elseif ($entry.kind -eq 'review') {
        "accepted = $($d.accepted.chunk_id -contains $target)"
    }
}
```

关注 `found by q5` 后面的 `selected by q5 = False`。再看补查时的 `selected by r1_1 = True` 和 `accepted = True`。这就把问题定位到了研究员的选材环节。仅凭正文缺少某个事实就去扩大检索范围，可能改错地方。

### 从数据库做交叉检查

要从数据库核实状态顺序，在项目根目录、同一窗口执行只读查询。下面使用默认数据库文件，若设置了 `STUDIO_DB`，请把路径换成对应文件。

```powershell
@'
import sqlite3
import sys

db = sqlite3.connect("file:var/studio.sqlite3?mode=ro", uri=True)
try:
    for row in db.execute("""
        SELECT seq, json_extract(body, '$.data.state')
        FROM events
        WHERE trace_id = ? AND json_extract(body, '$.kind') = 'state'
        ORDER BY seq
    """, (sys.argv[1],)):
        print(row)
finally:
    db.close()
'@ | .\.venv\Scripts\python.exe -X utf8 - $run.trace_id
```

如果 HTTP 快照能查到而 SQL 没有行，先对照数据库路径和 `trace_id`。第 2 节的内存库与这里的文件库相互独立。若 SSE 等在 `plan` 之后，先查快照中的 `awaiting_approval`。

### 前端只需顺着这几处看

| 想追踪的行为 | 从哪里读 |
| --- | --- |
| 提交与重连 | [useResearch.ts](../frontend/src/lib/useResearch.ts) 管理活动任务和回放。[transport.ts](../frontend/src/lib/transport.ts) 的 `subscribe` 按序号去重、遇到缺帧重新连接，`applyEvent` 让离线记录和实时事件共用更新逻辑 |
| 并发与调用树 | [AgentGraph.tsx](../frontend/src/studio/AgentGraph.tsx) 显示角色与任务批次，[snapshot.ts](../frontend/src/trace/snapshot.ts) 的 `snapshot` 从事件还原瀑布图与调用关系 |
| 角标与出处 | [ReportBody.tsx](../frontend/src/report/ReportBody.tsx) 处理报告正文，[Sources.tsx](../frontend/src/report/Sources.tsx) 展示引用详情 |
| 静态站如何检索 | [search.ts](../frontend/src/lib/search.ts) 的 `BrowserIndex` 在浏览器中处理本地语料。改检索规则时，还要核对 [前后端检索测试](../frontend/tests/search.spec.ts) |

静态站里的事件也可以做同样的正文拼接检查。[scripts/export_demo.py](../scripts/export_demo.py) 中的 `export_demo` 逐题创建内存库跑引擎，`_validate` 检查序号、结束事件、正文和来源。运行 `.\.venv\Scripts\python.exe -m scripts.export_demo --check` 可以只读校验已导出的文件。

**分片前为什么要做一次脱敏？** [backend/privacy.py](../backend/privacy.py) 中的 `public_copy` 递归处理快照、事件等结构里的常见凭据和内部推理字段。`redact_text` 处理文本。若凭据刚好跨越两段正文，分别检查两段就可能漏掉。引擎因此先对完整报告做一次处理，再逐段发出，并将实际发送的文字拼回 `run.report`。这也使中途取消时保留的正文与已发送部分一致。

**运行边界。** 这套部署按本机单进程设计。`RunManager.active` 和审批用的 `Future` 在进程内，默认最多同时接收 8 个活跃任务。服务重启后 `recover` 会将未完成任务标记为失败并保留旧轨迹，新进程无法从中间自动恢复模型调用。问题、报告和普通偏好仍会存储。共用一份记忆库，缺少多用户身份与权限隔离，演示请使用非敏感材料。

## 9　用测试和评测结束这一天

先挑三条测试读。每条测试都给了一个可验证的问题。想看执行过程，可以在对应函数断点处运行单个测试。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_engine.py::test_critic_gap_triggers_new_lookup_before_writer
.\.venv\Scripts\python.exe -m pytest -q tests/test_engine.py::test_reversing_worker_completion_order_preserves_the_review_window
.\.venv\Scripts\python.exe -m pytest -q tests/test_api.py::test_sse_real_frames_replay_and_resume
.\.venv\Scripts\python.exe -m pytest -q tests/test_registry.py::test_late_success_from_an_old_generation_cannot_reset_breaker
```

第一条检查补查是否真的发生在写作之前。第二条检查 SSE 帧与续传。第三条检查旧请求迟到的成功结果能否误关熔断器。想看真实模型分支如何验证工具权限，继续读 [test_real_workflow.py](../tests/test_real_workflow.py)，其中使用模拟 HTTP 响应测试兼容接口。

### 同一批题，三个对照组

```powershell
.\.venv\Scripts\python.exe -m backend.eval.run_benchmark --output-root .local\practice
```

本次练习的报告在 `.local\practice\docs\EVAL_REPORT.md`。省略 `--output-root` 会重新生成项目的 [中文评测报告](EVAL_REPORT.md)、[逐题结果](../backend/eval/results.json) 和 [前端评测数据](../frontend/public/demo/eval.json)。把一条失败记录与同题其他组并排看，顺着以下顺序读。

1. [eval/run_benchmark.py](../backend/eval/run_benchmark.py) 的 `inputs` 校验 [dataset.json](../backend/eval/dataset.json) 中基础、多跳与对抗三组各 10 题。`evaluate` 给每个样例创建独立内存库，传给推理策略的是问题与故障注入次数，参考标注留给评分器。可检查 [防止参考信息进入推理的测试](../tests/test_benchmark.py)。
2. [eval/strategies.py](../backend/eval/strategies.py) 的 `execute_strategy` 运行三种离线策略。Direct 依据预置通识规则直接回答，Single 用一个 Researcher 调工具，Multi 走完整的四角色引擎。后两者都要处理工具异常。
3. [eval/metrics.py](../backend/eval/metrics.py) 的 `score_case` 检查是否完成、参考事实是否覆盖、角标能否回到本次工具检索到的原文，以及是否按要求拒答或保留冲突。`summarize` 用命中总数除以机会总数汇总，分母为零时返回 `null`。例如 Direct 没有引用，不能据此宣称它的引用准确率是 100%。
4. [eval/report.py](../backend/eval/report.py) 的 `render_report` 把结果转成中文表格和失败分析，`write_results` 将报告与 JSON 一起写入指定目录。[评测实验室](../frontend/src/eval/EvalView.tsx) 负责展示这些产物。

**手动给 B01 打分。** 它问工具发现的方法和输入参数字段。打开数据集第一条，找到 `tools/list`、`inputSchema` 两个事实。如果正文只给出前者，即使报告顺利生成、所有引用都能回查，这题的事实命中也只有 1/2。接着读 `_matched`，同一个词组中的候选写法满足一种即可，一条事实要求的不同词组则都要命中。再看 `_citations`，普通陈述逐条核原文，冲突归纳和两份规格的差值还要分别通过 `_conflict_supported` 和 `_difference_supported` 的联合校验。

### 单独检查检索、引用顺序和补查

[eval/diagnostics.py](../backend/eval/diagnostics.py) 的 `retrieval` 直接拿题目查索引，不经过 Planner。一题中多条事实可能共用一段资料，所以这里对每题的 `(doc_id, paragraph)` 去重。26 道有来源的题共标出 38 个目标段落。打开[检索与消融](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=diagnostics)，切换 Top 1、3、5，点击 M10 的遗漏条目。注意 RRF 第 5 名是 `quantum-07:p1:c1`，重排后第五名来自另一篇文档。再查 M10 的多智能体回答。这能解释为什么原题一次检索的效果和拆题后的最终通过率不同。

`evidence_order` 再查同一批标注段落在最终来源表中的位置。例如 [M10 的多智能体回答](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?case=M10&arch=multi) 引用了 `quantum-07:p1:c1`，编号是 3。它计入完整来源覆盖，不计入前两条。读完可以试着找出 M01 中另一个同样的例子。

`refinement` 将主实验的 30 道多智能体任务与另外 30 次关闭补查的复测逐题配对。只把 `max_reflections` 从 2 改成 0，Critic 和工具重试都保留。看 JSON 中的 `gained` 与 `lost`，即使总分相同，也可能有题目从对变错。本次两张清单都为空，说明额外补查没有改变这批题的通过情况。回到第 2 节工作台范例，关闭补查会留下信息缺口。这个范例不在计分题集中，两种观察可以同时成立。

运行 `python -m backend.eval.run_benchmark --check` 会复跑主对照和补查消融。程序跳过环境、时间和耗时的差别，逐题核对输出与判分。这里测的是固定语料上的离线流程。事实匹配依赖预设词组及变体，引用能回溯也不保证发表源本身正确。Direct、Single、Multi 同时改变了多个环节，三组差距无法单独归因给某一个角色。

### 合上代码后，试着答出这三题

1. **为什么「上下文压缩」需要补查？** 先看 `plan` 的展开上限，再核对第一次 `review` 的反馈，最后用 `refine` 和新片段 ID 证明发生了补查。
2. **为何研报能引用已经从观察窗口消失的片段？** 打开 `compression` 看 `retained_ids`，再到 `session.evidence` 找未压缩的 `Hit`。窗口和原文分开保存。
3. **如何判断一条失败属于检索、审查还是写作？** 先在 `observation.chunk_ids` 对应的数据中找目标片段，再看 `Claim` 和 `Review.accepted`，最后查 `sources` 和正文角标。沿这条路径找到证据第一次消失的位置，就知道应在哪个函数里继续调试。
