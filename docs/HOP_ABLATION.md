# 二跳消融实验记录

**能否只用首轮取得的线索，找到原问题检索不到的证据？** 在 12 个刻意保留书目依赖的样本上，定向补查比关闭补查多完成 12 题。把查询换回原题、保持同样的检索次数，12 题都没能补齐第二份证据。

| 策略 | 双源通过 | 检索总次数 | 每题估算 Token | 每题墙钟均值 |
| --- | ---: | ---: | ---: | ---: |
| Single-ReAct | 0/12 | 12 | 1,221.17 | 3.797 ms |
| Multi-Agent · No-Refine | 0/12 | 48 | 4,464.92 | 15.182 ms |
| Multi-Agent · Full | 12/12 | 72 | 6,232.58 | 21.130 ms |
| 附加对照 · 重搜原题 | 0/12 | 72 | 6,660.58 | 21.922 ms |

Full 与 No-Refine 的配对结果为 12 胜、0 负、0 平，净增 **100 个百分点**。每题多 1,767.67 个估算 Token、5.947 ms，12 题合计多 21,212 个估算 Token。时延差用逐题未取整的中位数作差后再平均。

## H01 的最短复核路径

1. 打开 [H01 的逐步回放](https://eason20050822.github.io/deepresearch-agent-studio/#/eval?lab=hop&case=H01)。首轮混合检索命中 Whisper 项目书目。原句只把它和论文 `2212.04356` 连起来。
2. Critic 在已观察的原句中抽取编号，检查是否有另一份带同编号和数值的作者摘要。缺口事件携带书目片段 ID，补查词就是这个编号。
3. Refine 用本地向量与 BM25 取回摘要。Writer 引用书目和摘要，交付监督数据累计 68 万小时的结论。关闭补查时保留书目，不能交付时长。
4. 执行 `python -m pytest -q tests/test_hop.py`。改动正文里的桥接编号会改变查询，删掉目标文献、伪造引用或加入泄漏关键词都会被检出。

## 怎样排除其他解释

- **清楚划分处理变量。** 主对照共用 Planner、Researcher、Critic、Writer、语料和首轮工具结果。唯一开关是 `max_reflections=0/1`。附加对照只把反馈中的查询替换为原题，保留相同的工具模式与次数。Single-ReAct 是现有离线策略，不能推断所有单智能体都做不到二跳。
- **没有按轮次藏文档。** [独立索引](../backend/eval/hop_corpus.json) 的 32 份资料一次建库，16 份项目书目、16 份作者摘要，含 4 组干扰资料。全部可搜。项目书目日期取所固定的仓库提交日，作者摘要日期取论文首投日，原文链接锁定到核对的具体版本。中文片段为人工摘编，省去重复项目名，保留原始编号和指标条件。
- **先查泄漏再判结果。** 分别取 BM25、词项与同义概念向量、RRF、混合重排的全部正分候选，48 次原题检索中目标段出现 0 次。每个实际首轮子查询也逐一全库复核。换成书目编号时，各路前五均有目标段。这个保证只针对当前索引和这些查询。模型凭常识生成新关键词或换用其他嵌入模型，可能直接命中。
- **判分器不看开关。** [金标](../backend/eval/hop_challenge.json) 只用于审计与判分。沿用主表事实词组、工具原文及角标核验，额外要求编号和定量结果各有对应的正文引用。即使一步拿齐也能过。Critic 的结构检查只判断项目、编号、定量摘要能否连接，同一论文含多个指标时还需要更细的语义验证。
- **限制外推。** 这是人为控制词汇重叠的机制测试，题型都是项目书目到研究结果，属于同一家族。12/12 描述这批题上的确定性差异，不能解释成真实用户总体的预期收益。原 30 题开关均为 30/30，原始基准与这里分开记录。

## 复现

```bash
python -m backend.eval.run_hop_ablation --check
python -m backend.eval.run_hop_ablation --output-root .local/retest
```

[原始结果](../backend/eval/hop_results.json) 保存输入指纹、逐轮查询、角标、评审、报告及各臂四次墙钟样本。每题轮换执行顺序，让每个策略各占一次首位和末位。计时含模型决策、工具和轨迹写入，不含一次性建库与判分。表中每题先取四次中位数，再对 12 题平均。离线按非 ASCII 每字符约一个 Token、ASCII 每四字符约一个 Token 估计，重试对照只配平检索次数与模式。`--check` 每臂重跑一次，比较非计时字段，并用存档时间重算汇总。

## 逐题来源

| 题号 | 项目书目原行 | 论文摘要 | 核查重点 |
| --- | --- | --- | --- |
| H01 | [openai/whisper](https://github.com/openai/whisper/blob/86098128c0b4f24f0e2aa2994de830614b474227/README.md#L4) | [2212.04356](https://arxiv.org/abs/2212.04356v1) | 监督时长 |
| H02 | [google-research/bert](https://github.com/google-research/bert/blob/eedf5716ce1268e56f0a50264a88cafad334ac61/README.md#L191) | [1810.04805](https://arxiv.org/abs/1810.04805v2) | GLUE 分数与增幅 |
| H03 | [facebookresearch/faiss](https://github.com/facebookresearch/faiss/blob/347fd528fb424e219a90a7a16a5ea2a613b99fad/README.md#L45) | [1702.08734](https://arxiv.org/abs/1702.08734v1) | 选择内核峰值比例 |
| H04 | [vllm-project/vllm](https://github.com/vllm-project/vllm/blob/8c0310e5b47e3f817a4bb873bd8540bf503c3c5d/README.md#L14) | [2309.06180](https://arxiv.org/abs/2309.06180v1) | 等延迟下的倍数区间 |
| H05 | [SWE-bench/SWE-bench](https://github.com/SWE-bench/SWE-bench/blob/02e7a74ffd0b707aab73d203fe87bdc7c76afc8e/README.md#L31) | [2310.06770](https://arxiv.org/abs/2310.06770v3) | 问题数与仓库数 |
| H06 | [facebookresearch/segment-anything](https://github.com/facebookresearch/segment-anything/blob/dca509fe793f601edb92606367a655c15ac00fdf/README.md#L180) | [2304.02643](https://arxiv.org/abs/2304.02643v1) | 原图与掩码数量 |
| H07 | [openai/CLIP](https://github.com/openai/CLIP/blob/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6/README.md#L3) | [2103.00020](https://arxiv.org/abs/2103.00020v1) | 图文对数量 |
| H08 | [NVIDIA/Megatron-LM](https://github.com/NVIDIA/Megatron-LM/blob/d10c3d451fe82c8b1e2fb3b43677d4db2bcb230d/README.md#L149) | [1909.08053](https://arxiv.org/abs/1909.08053v4) | 规模与设备数 |
| H09 | [openai/consistency_models](https://github.com/openai/consistency_models/blob/e32b69ee436d518377db86fb2127a3972d0d8716/README.md#L3) | [2303.01469](https://arxiv.org/abs/2303.01469v2) | 两个数据集的一步 FID |
| H10 | [lm-sys/FastChat](https://github.com/lm-sys/FastChat/blob/587d5cfa1609a43d192cedb8441cac3c17db105d/README.md#L374) | [2306.05685](https://arxiv.org/abs/2306.05685v4) | 专家票与对话数 |
| H11 | [DeepSeek-AI/DeepSeek-V3](https://github.com/DeepSeek-AI/DeepSeek-V3/blob/9b4e9788e4a3a731f7567338ed15d3ec549ce03b/README.md#L29) | [2412.19437](https://arxiv.org/abs/2412.19437v2) | 完整训练算力消耗 |
| H12 | [microsoft/graphrag](https://github.com/microsoft/graphrag/blob/9f837908c0cac04e3673f52db5f64800ac1cadb9/README.md#L8) | [2404.16130](https://arxiv.org/abs/2404.16130v2) | 规模与两个改善维度 |
