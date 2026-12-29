# 本地 7B 配对实验协议

本文件和 [协议代码](../backend/eval/real_protocol.py) 在正式推理前提交。报告使用首个完整批次，保留失败，不挑选每题的最佳尝试。

| 分层 | 预先固定的题号 | 选择依据 |
| --- | --- | --- |
| 多跳对比 | M03、M05、M07、M09 | 分数与名次、两种芯片、两家车企、硬件与模拟 |
| 冲突 / 无答案 | A01、A02、A04、A06 | 两组教学模拟记录冲突、将来的全年销量、未覆盖的实验码距 |
| 论文追溯 | H01、H04、H07、H10 | 每隔三题抽一题，分别考察时长、倍数范围、数据集规模与两项数量 |

## 固定条件

- [Qwen2.5-Coder-7B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/tree/13fb94bfda8c8cf22497dc57b78f391a9acb426a)，对照 [官方 ModelScope 文件](https://modelscope.cn/models/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/files)。脚本拒绝 SHA-256 不等于 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c` 的权重。
- [llama.cpp b13731](https://github.com/ggml-org/llama.cpp/releases/tag/b13731)，单服务槽位、8,192 上下文、温度 0、种子 0、每次最多生成 640 Token，不开启提示缓存。两臂在同一进程交替先后顺序，每题独立的空内存库。禁用外网搜索。GPU 和实现差异可能改变输出。
- **Direct** 只收到统一闭卷指令和题面，按 JSON 返回回答和行为。**Harness** 的四个角色都由同一个 GGUF 生成决策，沿用研究状态机和混合索引。每个研究分支一次检索后选段，限一次反思。书目任务增加同编号定量摘要检查，补查必须原样使用 Critic 的查询。模型可以选择或拒绝已见片段，不能凭空给自己创建来源。
- 拒绝 JSON 之外的文本，允许剥除整段代码围栏。JSON、结构或工具策略错误最多用一次反馈重试。连续失败判整题失败，保留回包。越权编号逐项删除，无法逐字回查的摘要或结论整句删除，Writer 按原始证据组装。每次删除或拒绝计一次拦截，单次输出可能触发多次。重试数包含格式和策略两类，格式重试单列。没有任何离线模型兜底。
- **两臂共用原有 `score_case`**，以行为、标注事实词组与已写角标的可核验性判定。Direct 不要求引用，空分母保留空值。Harness 的 H 题另报双源支持。冲突题必须保留冲突与两项数值，拒答题不得添写题面以外的数字。固定短语匹配可能误判自由表达，报告要区分判分失败和事实错误。
- Token 逐请求累加服务端 `usage`，含重试。任务墙钟从首个决策前计到该臂完成，包括排队、工具、审查和合成，不含模型加载、建库或判分。并行请求时间不可直接相加。两臂的总调用预算不同，比较的是可交付系统，不能据此分离模型、资料、校验器各自的贡献。

## 复现和复核

```powershell
python -m scripts.run_real_llm_eval --run --server $LlamaServer --weights $ModelFile --device Vulkan0 --output-root .local/retest
python -m scripts.run_real_llm_eval --check --output-root .local/retest
python -m scripts.run_real_llm_eval --check
```

首行需要本地权重和兼容可执行文件。服务器只绑定 `127.0.0.1` 随机端口，使用临时凭据，退出时关闭自己的子进程。输出目录已有档案时拒绝覆盖。第二行只读复核新批次，第三行复核仓库归档。复核按每次请求匹配原始回包，在本机重新运行决策校验、检索、状态机和判分。它能发现档案内部的不一致，不能独立证明推理发生过或重测历史延迟。

## 事后诊断 · 只改变补查词的执行方式

[首批原件](https://github.com/eason20050822/deepresearch-agent-studio/commit/466ec149a5a80baa620e5a5337b0fec08393e4d5)已冻结。8 道研究流程失败题里都有分支在反馈重试后继续改写已确定的查询。为检验这个原因，单独在全部 12 道原题上重新测量三组。每连续六题覆盖三组的六种执行排列，两轮共 36 次任务，不复用首批回包。

1. Direct 和原 Harness 复现上面的协议。
2. 新增宿主直发组。仅当 Critic 已决定补查且分支还没有工具调用，宿主才把补查词直接发给混合检索工具。记录为 `host_queries`，省略向模型请求复述该动作的调用，不产生模型 Token。检索后仍需模型从真实观察中选段。所有其他角色、失败判定及采样参数不变。
3. 本轮主对照是宿主直发与同批原 Harness，另列闭卷结果供参考。两轮样本相同，诊断针对已知错误设计，不能充当盲测。旧 30 题和默认研究流程均保持原样。

在上述真实推理命令中追加 `--refine-control` 可生成独立档案。执行 `python -m scripts.run_real_llm_eval --check --refine-control` 可只读复核。
