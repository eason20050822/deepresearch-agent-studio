# 本机 Qwen2.5-Coder 7B 配对实测

**同一份 7B 权重，给它检索、核查与引用约束后，哪些题能补回来？** 12 道配对题中，闭卷通过 **2/12**，研究流程通过 **4/12**。逐题对照有 4 题从失败转为通过，2 题退步，0 题双方都过，6 题双方都没过。每题平均多用 7,873.25 个实际 Token。

[交互复查](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real) · [逐次原始请求与回包](../backend/eval/real_llm_results.json) · [事前协议](REAL_LLM_PROTOCOL.md) · [协议提交](https://github.com/eason20050822/deepresearch-agent-studio/commit/12bae33f68b7510b67f53c4cd2b334940d75bb7c)

**后续同题验证**　在独立复测中，原 Harness 仍为 4/12。让宿主直接执行已确定的补查词后为 11/12。[查看三组结果和唯一未通过的任务](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A06)

## 哪些问题变了

| 路径 | 通过 | 多跳对比 | 冲突与拒答 | 二跳追溯 |
| --- | ---: | ---: | ---: | ---: |
| Real-LLM Direct | 2/12 | 0/4 | 2/4 | 0/4 |
| Real-LLM + DeepResearch Harness | 4/12 | 2/4 | 0/4 | 2/4 |

直接回答只拿题面。研究流程让同一 GGUF 分别做规划、调用检索、选择片段、核查及安排引文。程序执行混合检索和状态转移，校验原句与证据编号，处理同口径冲突和无答案。两臂都按原有 [score_case](../backend/eval/metrics.py) 判分。直连无需提供库内引用，研究流程的 4 道追溯题另做双源检查，通过 2/4。

本组包含原题集的 8 道题和挑战集的 4 道题，沿用各自索引，未注入故障。A01、A02 使用教学模拟资料，不能靠记忆获知两份内部记录。A04、A06 考查拒答。两臂能访问的信息、调用次数和输出约束不同，只能比较这两套系统对固定样本的交付表现。要判断定向补查的单独作用，请看[等检索次数的二跳消融](HOP_ABLATION.md)。

## 成本与拦截

| 路径 | 请求 | 输入 Token | 输出 Token | 合计 | 每题平均 | 每题墙钟 | 总墙钟 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct | 14 | 2,753 | 645 | 3,398 | 283.17 | 11.75 s | 140.98 s |
| Harness | 184 | 90,002 | 7,875 | 97,877 | 8,156.42 | 122.90 s | 1474.78 s |

| 路径 | 去除围栏 | 格式重试 | 策略重试 | 宿主拦截 | 补查轮数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct | 0 | 2 | 0 | 4 | 0 |
| Harness | 2 | 9 | 30 | 70 | 10 |

请求含失败重试。Token 逐次读取服务端 `usage`。每题墙钟以 `perf_counter_ns` 包围整条路径，含排队、工具、核查和合成。并发调用有重叠，不累计各 HTTP 请求时长作为任务耗时。总墙钟为各题时间之和，整批从首题到末题共 1615.81 秒，均不含加载权重。首批推理时本机另有推理作业并行，个别请求明显变慢。这里记录共享机器上的实际等待时间，不作独占硬件测速。

计数按输出中被拒绝的动作、编号或引句记录，同一次输出可以触发多项拦截。格式重试只统计无法解析、被截断或不符合结构的回包。去掉 Markdown 围栏单独计数。Critic 给出的业务缺口和冲突记录保存在 `reviews` 中，不混进格式错误或模型拦截数。首批 Harness 的 70 次拦截包含 9 次 JSON 解析失败、15 次工具策略违规、26 次补查词偏离与 20 次不受支持的引句。A04、A06 的草稿都正确拒答，但分支连续违约导致整题失败。M07 的 20 次请求里有两条补查分支重试后仍改写查询，最终保留失败。

## 逐题稽核

每格的前后两个值依次为 Direct 和 Harness。对可回答题，原评分器把未按要求作答统一归到“过度拒答”。下表将其中输出 `conflict` 的情形标作“误报冲突”，保留原始分数和档案分类。点题号后，切换「逐次模型调用」查看原始输入、输出与宿主决策。

| 题号 | Direct | Harness | Token | 墙钟秒数 | 补查轮数 | 拦截次数 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| [M03](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=M03) | 执行失败 | 执行失败 | 647 / 8,478 | 40.46 / 165.62 | 1 | 2 / 5 |
| [M05](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=M05) | 误报冲突 | 通过 | 244 / 6,300 | 15.58 / 136.00 | 0 | 0 / 4 |
| [M07](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=M07) | 误报冲突 | 执行失败 | 244 / 10,991 | 15.73 / 197.19 | 1 | 0 / 10 |
| [M09](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=M09) | 执行失败 | 通过 | 667 / 6,044 | 41.78 / 123.69 | 0 | 2 / 3 |
| [A01](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=A01) | 拒答或冲突处理失败 | 执行失败 | 217 / 10,235 | 3.89 / 160.76 | 1 | 0 / 8 |
| [A02](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=A02) | 拒答或冲突处理失败 | 执行失败 | 203 / 8,746 | 0.47 / 19.70 | 1 | 0 / 7 |
| [A04](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=A04) | 通过 | 执行失败 | 191 / 7,043 | 0.49 / 14.37 | 1 | 0 / 5 |
| [A06](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=A06) | 通过 | 执行失败 | 203 / 9,346 | 2.01 / 78.19 | 1 | 0 / 7 |
| [H01](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=H01) | 误报冲突 | 执行失败 | 210 / 6,569 | 10.66 / 161.92 | 1 | 0 / 5 |
| [H04](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=H04) | 过度拒答 | 通过 | 196 / 8,947 | 3.93 / 204.47 | 1 | 0 / 6 |
| [H07](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=H07) | 过度拒答 | 执行失败 | 186 / 7,146 | 4.06 / 168.53 | 1 | 0 / 5 |
| [H10](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=H10) | 过度拒答 | 通过 | 190 / 8,032 | 1.92 / 44.33 | 1 | 0 / 5 |

## 真实失败案例与纠正边界

以下调用编号从 1 开始，按每题每组的请求发出顺序编号。打开题目后，在「逐次模型调用」里选择对应序号，展开完整请求即可看到模型原话、拦截事件和最终放行的结构。

### 1. [M05 · 有了资料仍把优劣说反](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=M05)

直连把两种芯片的容量写成 16 GB 和 8 GB。查到的原始资料分别给出 MI325X 单卡 256 GB、6 TB/s，Ironwood 单芯片 192 GB、7.37 TB/s。[AMD 单卡规格](https://www.amd.com/en/products/accelerators/instinct/mi300/mi325x.html) · [Google 单芯片规格](https://blog.google/innovation-and-ai/infrastructure-and-cloud/google-cloud/ironwood-tpu-age-of-inference/)

研究流程第 1 次请求漏了最外层 JSON 右花括号，第 2 次请求才修好。第 11 次 Writer 又写出“容量和内存带宽上均优于 MI325X 单卡”。两份资料的容量实际是 192 < 256。宿主分别拦下跨来源拼接的摘要和不受原句支持的结论。`accepted` 中仅保留顺序，最终由 Writer 按已核验原文组装，10 个角标全部有效。这次纠正依赖严格摘录，系统没有通用的数字推理裁判。

### 2. [M03 · 能解析的 JSON 仍然不合格](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=M03)

直连连续两次用 `BM25` 和 `RRF` 当顶层字段，缺少约定的 `answer`。它还把 RRF 展开为 `Retrieval-Readjustment Fusion`，并写成调整原始分数。项目实现按名次累加倒数贡献，见 [rrf](../backend/rag/index.py)。程序因结构错误明确判失败，没有把字段校验说成识别出了术语错误。原 Harness 已取回两路证据，仍有一次补查分支连续偏离指定查询，最终按失败保留。

### 3. [A01 · 用计算器重复最高值，不能解决冲突](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=A01)

直连回答无法确认。该题的两份教学模拟记录只有检索组能看到，判分要求列出冲突。Harness 第 5、6、10 次调用提议执行 `python_safe_calc`，输入都是 `840`。此时应当完成选段，这些多余动作被拒。Critic 在观察池中找到了同一口径的 620 和 840 token/s，禁止用最高值或均值消歧。

第 13、14 次请求又把精确的核验条件改写成近似表述。两个值在草稿中都有来源，协议仍将连续失败的分支计为整题失败。**冲突被识别**和**任务通过**是两件可以独立检查的事。

### 4. [H01 · 虚构训练时长，补齐原文后仍未交付](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=H01)

直连把 2022 当成论文编号，写了 1,000 小时。Harness 首轮只命中书目，使用 `2212.04356` 后拿到作者给出的 68 万小时。[Whisper 仓库](https://github.com/openai/whisper/blob/86098128c0b4f24f0e2aa2994de830614b474227/README.md#L4) · [论文摘要](https://arxiv.org/abs/2212.04356v1)

并行补查还有一个关于总时长的自然语言问题。第 13 次请求返回的查询少了末尾问号，严格相等校验第二次未通过。主证据链已经成立，但这条多余分支让整题失败。修复方向是减少已确定参数的重复生成。

### 5. [H04 · 模型选中了另一篇论文](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&case=H04)

第 12、14 次请求沿 `2309.06180` 找到项目书目与作者摘要。第 16 次请求从另一分支选择了 `abs-241016144:p1:c1`。它确实在观察池中，却是另一篇关于 CPU 的文章。仅检查编号存在会放过这个错误。Critic 查验书目与摘要正文中的论文编号，最后只把匹配的一对交给 Writer。[vLLM 作者的对照结果](https://arxiv.org/abs/2309.06180v1) · [干扰项 BitNet](https://arxiv.org/abs/2410.16144v2)

两条事实和两份引用都通过，额外的模型缺口仍未消失，所以原始交付状态是 `partial`。按既有答题口径，部分回答若满足全部标注事实且角标有效，允许通过。首批没有出现未观察到的虚构片段 ID，本例揭示了引用真实却不相干的风险。

## 首批运行与复核

- 模型为 [Qwen2.5-Coder-7B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/tree/13fb94bfda8c8cf22497dc57b78f391a9acb426a) Q4_K_M，文件 4,683,073,536 字节。SHA-256 为 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`。
- 本机使用 [llama.cpp b13731](https://github.com/ggml-org/llama.cpp/releases/tag/b13731)，Windows，Vulkan0: NVIDIA GeForce RTX 5060 Laptop GPU。一次只处理一个生成槽位，温度 0、种子 0，8,192 上下文，输出上限 640 Token。推理只往本机回环地址发送请求。
- 批次开始于 2026-12-29T10:28:34.136931+00:00，结束于 2026-12-29T10:55:29.948830+00:00。服务通过 `CTRL_BREAK_EVENT` 关闭，退出码 0，已核对进程与端口释放。逐题记录的规范化 SHA-256 为 `eddb03b5e3e743d91d5b07bbb87f59be7c0f95a8f69e17b37eb4926d674f8098`。
- 运行 `python -m scripts.run_real_llm_eval --check`，按原始请求逐个匹配回包，重走状态机、检索、输出约束与判分。重放可以检查内部一致性，不能重测计时。要启动新推理请参照[复现命令](REAL_LLM_PROTOCOL.md)另存批次。

## 同题修复复测 · 把已确定的补查词直接发给工具

在[首批 198 次调用归档](https://github.com/eason20050822/deepresearch-agent-studio/commit/466ec149a5a80baa620e5a5337b0fec08393e4d5)后，逐题追查失败事件。8 道 Harness 失败题里都有模型改写既定补查词且反馈重试仍未通过的分支。问题出在把已经确定的参数再交给模型复述。为了检验这个解释，先[固定干预与顺序](https://github.com/eason20050822/deepresearch-agent-studio/commit/37a21421c640305660b677d03a5fb75e3545571b)，再对全部 12 道题重新运行三组，覆盖每一种执行排列各两次。没有调宽判分或增加重试预算。

**唯一干预**　[Researcher 的 `pin_refine` 开关](../backend/core/researcher.py)让宿主把审核阶段已给出的补查词直接交给检索器。19 次这样的动作逐条记录在 `host_queries` 中，不计作模型调用。取回片段后仍由 Qwen 选段。所有组继续校验片段、原句、工具权限和证据冲突。该开关只在独立复测的宿主直发组启用，旧流程可直接复现。

| 组别 | 通过 | 请求 | 总 Token | 每题 Token | 平均墙钟 | 中位墙钟 | 拦截 | 去围栏 | 格式 / 全部重试 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct | 2/12 | 14 | 3,398 | 283.17 | 2.16 s | 0.46 s | 4 | 0 | 2/2 |
| 原 Harness | 4/12 | 184 | 97,877 | 8,156.42 | 17.79 s | 17.10 s | 70 | 2 | 9/39 |
| 宿主直发 | 11/12 | 167 | 97,840 | 8,153.33 | 17.13 s | 16.66 s | 51 | 3 | 10/30 |

[![同一批 12 道题的三组实测、分题型通过数与调用成本](assets/real-control.png)](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A01)

- **对照是否稳定？** 首批和复测中的 Direct 与原 Harness 分别有 12/12 题的判分、报告和 Token 用量完全一致。响应 ID 不复用。同批原 Harness 与宿主直发组的 12 次首轮检索集合和首次 Critic 评审均相同。
- **多解决多少题？** 相对同批原 Harness，宿主直发 7 胜、0 负、5 平，净增 58.33 个百分点。4 道多跳通过 4 道，4 道冲突与拒答通过 3 道，4 道二跳均通过双源核验。共 72 个角标回查有效。
- **是否省成本？** 减少 17 次请求，但总 Token 仅减少 37。M03 多用了 1,254 个 Token，因为原来被丢弃的分支现在确实取回并处理了材料。不要用减少的请求数估算节省的 Token。
- **为什么还差 1 题？** [A06](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A06) 的已知查询现在已经执行。第 15 次调用却返回 5 个片段 ID，超出 3 个的上限。宿主没有替模型挑前三段，仍按协议判失败。草稿中的正确拒答不抵消分支失败。
- **可推断范围。** 这是看过首批错误后的同题诊断，只有 12 题。两批机器负载不同，例如两批原 Harness 平均耗时分别为 122.90 秒和 17.79 秒，不能把跨批差值当成代码加速。验收以同批对照为准，不外推生产吞吐、商业模型或盲测正确率。

[交互式三组对照](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=real&control=1&case=A01) · [完整复测档案](../backend/eval/real_refine_control.json)。复测共 365 次模型调用，UTC 时间从 2026-12-29T11:00:30.550289+00:00 到 2026-12-29T11:07:55.540894+00:00。进程退出码 0，回环端口已释放。复核命令为 `python -m scripts.run_real_llm_eval --check --refine-control`。
