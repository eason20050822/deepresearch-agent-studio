# 寒假 3 天零基础吃透 DeepResearch Studio

每天约一小时。先带着一个问题看演示，再读下面的 **6 个文件**，最后改一行代码，观察哪条测试能抓住错误。第三天试着不看稿讲完 [90 秒演示](INTERVIEW_PLAYBOOK.md#90-秒现场演示)。

## 准备一份可以改坏的副本

在仓库根目录打开 PowerShell，运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\start_local.ps1`。浏览器打开后，保留这个窗口。第一次安装需要联网。

在根目录另开一个 PowerShell，执行下面几行。输出的临时目录就是练习区，只在这里编辑。下文的 pytest 是自动检查代码行为的工具。

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$lab = Join-Path $env:TEMP ("DeepResearch-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $lab | Out-Null
Copy-Item -LiteralPath .\backend,.\tests,.\pyproject.toml -Destination $lab -Recurse
Push-Location -LiteralPath $lab
Get-Location
```

**四个实验都控制在 5 行以内。** 每次先跑给出的命令，看到 `passed` 再改。保存后重跑，读第一处 `FAILED`，撤销修改、保存，再跑到绿色。练习区的改动只影响测试，浏览器仍使用原仓库。

## Day 1 · 哪些任务能一起做？

在[研究工作台](https://eason20050822.github.io/deepresearch-agent-studio/)选「多智能体架构」，打开「运行轨迹」。把 Trace 当作有时间戳的执行记录。找出先出发的 `q1–q4`、随后执行的 `q5`，再找核查后才出现的 `r1_1`。

| 必读文件 | 顺着函数找答案 |
| --- | --- |
| ① [state.py](../backend/core/state.py) | `transition` 查合法的状态变化，也挡住未获审批的研究。`ready_tasks` 筛出前置任务已完成的子问题，再按优先级排序。 |
| ② [engine.py](../backend/core/engine.py) | 从 `ResearchEngine.execute` 进入 `_loop` 和 `_research`。每批创建多个任务，`asyncio.gather` 按输入顺序返回结果，随后统一合并。 |
| ③ [researcher.py](../backend/core/researcher.py) | 跟一次 `ResearcherAgent.research`。研究者看到工具返回的片段后，决定改写查询、继续检索或结束。一个分支最多做 3 次工具动作。 |

### 实验 1 · 让下游抢跑

在 `ready_tasks` 中删掉 ` and set(item.depends_on) <= completed`，保留 `if item.id not in completed`。

```powershell
& $py -m pytest -q tests/test_state.py -k planning_approval
```

第一批从 `['b', 'a']` 变成 `['b', 'a', 'c']`。任务 c 需要 a 和 b 的结果，优先级排序本身无法保证依赖关系。

**今天能讲清楚就过关**　状态机决定整项研究何时进入核查，依赖图决定这一轮谁能并发。分支完成的先后顺序不会决定共享摘要先保留哪条证据。

## Day 2 · 为什么有引用还会答错？

打开 [A04 的原始回答](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?case=A04)。题目要 2032 年实际销量，Single-ReAct 引用了 2025 年资料。切到 Multi-Agent，找出它拒答的具体原因。

| 必读文件 | 顺着函数找答案 |
| --- | --- |
| ④ [rag/index.py](../backend/rag/index.py) | `HybridIndex.search` 同时算 BM25 关键词分和向量相似度。`rrf` 用名次合并两张榜，`_rerank` 再看正文覆盖、精确匹配与来源权重。 |
| ⑤ [critic.py](../backend/core/critic.py) | `check_evidence` 用 `is_grounded` 核对原句和片段编号，再检查主体、年份与口径。`detect_conflicts` 查同一指标、范围和单位下的不同数值。 |

### 实验 2 · 让同一张榜重复投票

在 `rrf` 中把 `enumerate(dict.fromkeys(ranking), 1)` 改为 `enumerate(ranking, 1)`。

```powershell
& $py -m pytest -q tests/test_rag.py -k rrf_favors
```

第一张榜是 `[x, x, y]`。原来 x 只得 `1/61`，现在多得 `1/62`，y 还从第 2 名掉到了第 3 名。不同榜都命中才值得加分。

### 实验 3 · 让核查器只看被选中的证据

在 `check_evidence` 中把 `detect_conflicts(list(evidence.values()))` 改为 `detect_conflicts(candidates)`。

```powershell
& $py -m pytest -q tests/test_scope.py -k conflicting_observations
```

`review.passed` 会变成 `True`。研究者只选了 840 token/s，已检索到的 620 token/s 被漏掉。两条都是[专门构造的冲突样本](../backend/data/conflicts.json)，不代表真实芯片性能。

**今天能讲清楚就过关**　检索找到相关段落，角标证明能回到原文，核查还要确认原文真的回答了问题，并寻找反证。

## Day 3 · 从模拟网关到 DeepSeek

**先看真实回包。** 打开[本机 Qwen 7B 的配对档案](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=A01)，切换 Direct 与 Harness，检查同一题的原始回答和交付结果。运行 `python -m scripts.run_real_llm_eval --check` 可以在没有显卡和密钥的机器上复核档案。这个命令不重新推理。[真机实测报告](REAL_LLM_REPORT.md)

**⑥ [llm/client.py](../backend/llm/client.py)**　从 `LLMClient.complete` 找到离线与真实请求的分支。`_request` 向配置地址追加 `/chat/completions`，`_decode` 要求回答是 JSON 对象。真实请求失败会报错。

### 实验 4 · 取消一次格式兼容重试

在 `_request` 中把 `for attempt in range(2):` 改为 `for attempt in range(1):`。

```powershell
& $py -m pytest -q tests/test_llm.py -k compatibility_fallback
```

模拟网关第一次明确拒绝 `response_format`，去掉这个参数再发一次才会成功。改动后只发一次，抛出 `LLMError`。还原后再跑下面的本机联调，不需要 Key，不产生模型费用。

```powershell
& $py -m pytest -q tests/test_local_compatible.py tests/test_real_workflow.py
Pop-Location
```

### 用同一道题跑一次真实 API

1. 在[本机工作台](http://127.0.0.1:5173/?local=1#/studio)选「本机离线」，输入 **RRF 倒数排名融合如何计算？**，点击「开始研究」。记下耗时、Token 和引用段落。
2. 切到「真实 API」，打开「API 设置」。依次填写地址 `https://api.deepseek.com`、模型 `deepseek-flash`，最后填自己的 API Key。地址不加 `/chat/completions`。以官方当前[模型列表与价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)和 [JSON 输出示例](https://api-docs.deepseek.com/zh-cn/guides/json_mode/)为准。
3. 关闭「允许联网补查」，保存后再跑同一题。关闭搜索仍会把课题、偏好和入选证据发送给模型，一次研究可能产生多次计费请求。用公开问题，不把 Key 写进源码、截图或聊天。
4. 在「运行轨迹 → 模型」查看各角色的输入与输出，再点报告角标核对 RRF 公式。记录两次的耗时、Token、来源和是否答对。费用默认单价为零，实际账单看供应商。结束后刷新页面清掉临时密钥。

「检查连接」只验证本机服务。遇到 401 先核对地址和密钥，429 先检查限流，输出格式报错就检查模型是否支持 JSON。没有可用密钥时，保留模拟网关测试结果，并明确说明未跑付费模型。

### 合上代码，回答面试官

- **有了并发，为什么还要限制补查？** 并发减少等待，补查仍会消耗工具调用和上下文。`_loop` 会检查轮次上限，查询和证据都不变时提前收尾。
- **多通过 8 题，全靠补查吗？** 固定离线题上，单智能体 22/30，完整流程 30/30。关闭补查仍是 30/30，工具调用从 222 降至 208。这个实验不能把增益单独归给补查。
- **100% 能写进简历吗？** 写清“固定 30 题离线回归通过 30 题”，同时给出单题估算 Token 约为单智能体的 4.88 倍。真实模型单题试跑另记。

**有余力再花十分钟做反证练习。** 打开[声明审校入门](CLAIM_AUDIT.md)，预测删掉一条新记录后哪些结论仍成立。再到[四组盲测](BLIND_V3_REPORT.md)里找一条研究者早已取回的反证，说清楚后来是谁把它写进报告的。练习使用虚构材料，盲测使用独立的资料卡和真实回包。

[继续读源码](ARCHITECTURE_AND_WALKTHROUGH.md) · [核对原始评测](EVAL_REPORT.md) · [练习 34 道追问](INTERVIEW_PLAYBOOK.md)
