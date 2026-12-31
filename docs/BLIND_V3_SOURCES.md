# 盲测资料核对表

[盲测报告](BLIND_V3_REPORT.md) · [检索卡片](../backend/eval/blind_v3/corpus.json) · [定位与完整 SHA-256](../backend/eval/blind_v3/sources.json) · [题目](../backend/eval/blind_v3/questions.json) · [判分键](../backend/eval/blind_v3/gold.json)

88 张卡片对应 43 份一手材料（同一 URL 的不同行号或页码合并）。每卡一段。页面中的“原句”指卡片中的句子，它由原表或摘要归一为中文，方便逐字段复核。回到原始文献时，请同时核对表头、单位、年份、版本和小数位。有些定位词跨列，搜索时可只用数字。

- 编号 C01 即 `card01`。语料的署名、发布日期和检索词见卡片 JSON。书目固定到提交和行号，论文固定到摘要版本。论文卡年份为对应版本的年份。
- 86 张卡有来源字节指纹，共 42 个不同 SHA-256。网页为采集到的响应正文，论文为摘要页，PDF 为整份文件，GitHub 为原始 Markdown。C17、C38 的国际电信联盟网页在封存时仅核对可见文字，未取得稳定的原始响应，指纹留空。
- 查阅日为 2027-01-01，按北京时间记。网页会更新，同一内容也可能因动态标记改变指纹。核对自备快照时，可把文件放在同一目录运行 `python -m scripts.report_blind_v3 --sources-only --source-dir 目录`。该命令不下载文件，不判定语义。
- 受控资料库只收录这些记录。材料可能来自同一份公报，不能把一张表拆成两段就算两家来源。公开材料的查阅需要联网，原表、整篇论文与网页副本不随包分发。

## 测完后对两张卡做的补充核对

2027-01-01（北京时间），另查 [ITU · Measuring digital development · Facts and Figures 2024](<https://www.itu.int/dms_pub/itu-d/opb/ind/D-IND-ICT_MDD-2024-4-PDF-E.pdf#page=15>)。PDF 第 15 页（印刷页 7）· Internet use in urban and rural areas · World 行，城市 83%、农村 48%，分别与 C17、C38 相符。两个比例的分母分别是全球城市居民和全球农村居民。

该 PDF 与原网页同属 ITU，不能作为第二家独立来源。它没有进入检索、提示词或判分。原网页的两项空指纹保持原样。[补充记录](BLIND_V3_SUPPLEMENT.json)仅保存定位与 PDF 文件 SHA-256。

`6e6c5d906fc6840935a5cbc54262f10f1df7767e91661cdf4a1e84d83f28af46`

用 `python -m scripts.report_blind_v3 --check --itu-pdf 文件路径` 可单独比对这个文件。

## 代码仓书目 · 6 张

| 编号 | 检索卡片原句 | 一手材料与位置 | 定位词 | 指纹前缀 |
| --- | --- | --- | --- | --- |
| C14 | LongBench 的项目书目列出 arXiv:2308.14508。 | [THUDM/LongBench · README](<https://github.com/THUDM/LongBench/blob/2e00731f8d0bff23dc4325161044d0ed8af94c1e/README.md#L7>) · [原始文件](<https://raw.githubusercontent.com/THUDM/LongBench/2e00731f8d0bff23dc4325161044d0ed8af94c1e/README.md>)<br>README.md 第 7 行 · 原始 Markdown 的 SHA-256 | `2308.14508` | `7de8f5cec8` |
| C55 | MAE 的项目书目列出 arXiv:2111.06377。 | [facebookresearch/mae · README](<https://github.com/facebookresearch/mae/blob/efb2a8062c206524e35e47d04501ed4f544c0ae8/README.md#L8>) · [原始文件](<https://raw.githubusercontent.com/facebookresearch/mae/efb2a8062c206524e35e47d04501ed4f544c0ae8/README.md>)<br>README.md 第 8 行 · 原始 Markdown 的 SHA-256 | `2111.06377` | `edda3ecd28` |
| C05 | LoRA 的项目书目列出 arXiv:2106.09685。 | [microsoft/LoRA · README](<https://github.com/microsoft/LoRA/blob/c4593f060e6a368d7bb5af5273b8e42810cdef90/README.md#L9>) · [原始文件](<https://raw.githubusercontent.com/microsoft/LoRA/c4593f060e6a368d7bb5af5273b8e42810cdef90/README.md>)<br>README.md 第 9 行 · 原始 Markdown 的 SHA-256 | `2106.09685` | `ce0b726fed` |
| C10 | Swin Transformer 的项目书目列出 arXiv:2103.14030。 | [microsoft/Swin-Transformer · README](<https://github.com/microsoft/Swin-Transformer/blob/f82860bfb5225915aca09c3227159ee9e1df874d/README.md#L8>) · [原始文件](<https://raw.githubusercontent.com/microsoft/Swin-Transformer/f82860bfb5225915aca09c3227159ee9e1df874d/README.md>)<br>README.md 第 8 行 · 原始 Markdown 的 SHA-256 | `2103.14030` | `50b1a1d1fb` |
| C30 | HumanEval 的项目书目列出 arXiv:2107.03374。 | [openai/human-eval · README](<https://github.com/openai/human-eval/blob/b9453e8f1865df0a0057a1383767caa400acfbcf/README.md#L9>) · [原始文件](<https://raw.githubusercontent.com/openai/human-eval/b9453e8f1865df0a0057a1383767caa400acfbcf/README.md>)<br>README.md 第 9 行 · 原始 Markdown 的 SHA-256 | `2107.03374` | `a6a3741a64` |
| C59 | Tree of Thoughts 的项目书目列出 arXiv:2305.10601。 | [princeton-nlp/tree-of-thought-llm · README](<https://github.com/princeton-nlp/tree-of-thought-llm/blob/8050e67d0e3a0fddc424d7fa5801538722a4c4cc/README.md#L20>) · [原始文件](<https://raw.githubusercontent.com/princeton-nlp/tree-of-thought-llm/8050e67d0e3a0fddc424d7fa5801538722a4c4cc/README.md>)<br>README.md 第 20 行 · 原始 Markdown 的 SHA-256 | `2305.10601` | `b4fbd30671` |

## 论文中的定量记录 · 12 张

| 编号 | 检索卡片原句 | 一手材料与位置 | 定位词 | 指纹前缀 |
| --- | --- | --- | --- | --- |
| C25 | 论文 2308.14508在2024年，按第一版中英双语基准口径，任务类别数量为6类。 | [Bai 等](<https://arxiv.org/abs/2308.14508v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `6 task categories` | `4f7f7cfcf6` |
| C28 | 论文 2308.14508在2024年，按第一版中英双语基准口径，数据集数量为21个。 | [Bai 等](<https://arxiv.org/abs/2308.14508v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `21 datasets across 6 task categories` | `4f7f7cfcf6` |
| C34 | 论文 2107.03374在2021年，按摘要中 Codex 默认评估口径，解题率为28.8%。 | [Chen 等](<https://arxiv.org/abs/2107.03374v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `solves 28.8%` | `507bf86591` |
| C41 | 论文 2107.03374在2021年，按每题采样100次口径，解题率为70.2%。 | [Chen 等](<https://arxiv.org/abs/2107.03374v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `70.2% of our problems with 100 samples` | `507bf86591` |
| C12 | 论文 2111.06377在2021年，按作者举例的输入图像口径，掩码比例为75%。 | [He 等](<https://arxiv.org/abs/2111.06377v3>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `e.g., 75%` | `5c53bd0d99` |
| C75 | 论文 2111.06377在2021年，按仅用 ImageNet-1K 的 ViT-Huge口径，分类准确率为87.8%。 | [He 等](<https://arxiv.org/abs/2111.06377v3>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `accuracy (87.8%)` | `5c53bd0d99` |
| C40 | 论文 2106.09685在2021年，按与 GPT-3 175B 的 Adam 全量微调比较口径，可训练参数缩减倍率为10000倍。 | [Hu 等](<https://arxiv.org/abs/2106.09685v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `trainable parameters by 10,000 times` | `77c51763d3` |
| C43 | 论文 2106.09685在2021年，按与 GPT-3 175B 的 Adam 全量微调比较口径，显存需求缩减倍率为3倍。 | [Hu 等](<https://arxiv.org/abs/2106.09685v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `GPU memory requirement by 3 times` | `77c51763d3` |
| C02 | 论文 2103.14030在2021年，按ADE20K 验证集语义分割口径，平均交并比为53.5分。 | [Liu 等](<https://arxiv.org/abs/2103.14030v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `53.5 mIoU on ADE20K val` | `2ef3a4163c` |
| C52 | 论文 2103.14030在2021年，按COCO test-dev 目标检测口径，边界框平均精度为58.7分。 | [Liu 等](<https://arxiv.org/abs/2103.14030v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `58.7 box AP` | `2ef3a4163c` |
| C09 | 论文 2305.10601在2023年，按二十四点任务中的作者方法口径，成功率为74%。 | [Yao 等](<https://arxiv.org/abs/2305.10601v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `success rate of 74%` | `0bf4f4df9e` |
| C69 | 论文 2305.10601在2023年，按二十四点任务中的 GPT-4 链式提示口径，成功率为4%。 | [Yao 等](<https://arxiv.org/abs/2305.10601v2>)<br>Abstract · 年份为所列论文版本年份，指纹对应摘要页 | `only solved 4% of tasks` | `0bf4f4df9e` |

## 统计资料与模型卡 · 70 张

| 编号 | 检索卡片原句 | 一手材料与位置 | 定位词 | 指纹前缀 |
| --- | --- | --- | --- | --- |
| C01 | 苹果公司在2024年度，按财年欧洲区口径，净销售额同比增速为7%。 | [Apple · Form 10-K](<https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm>)<br>Item 7 · Europe，2024 Change | `101,328 7 %` | `f244f1b269` |
| C11 | 苹果公司在2024年度，按财年美洲区口径，净销售额同比增速为3%。 | [Apple · Form 10-K](<https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm>)<br>Item 7 · Americas，2024 Change | `167,045 3 %` | `f244f1b269` |
| C13 | 苹果公司在2024年度，按财年全球合计口径，净销售额同比增速为2%。 | [Apple · Form 10-K](<https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm>)<br>Item 7 · Segment Operating Performance · Total net sales，2024 Change | `391,035 2 %` | `f244f1b269` |
| C33 | 苹果公司在2024年度，按财年日本区口径，净销售额同比增速为3%。 | [Apple · Form 10-K](<https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm>)<br>Item 7 · Japan，2024 Change | `25,052 3 %` | `f244f1b269` |
| C60 | 苹果公司在2024年度，按财年大中华区口径，净销售额同比增速为-8%。 | [Apple · Form 10-K](<https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm>)<br>Item 7 · Greater China，2024 Change，括号表示负数 | `66,952 (8) %` | `f244f1b269` |
| C88 | 苹果公司在2024年度，按财年亚太其他地区口径，净销售额同比增速为4%。 | [Apple · Form 10-K](<https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm>)<br>Item 7 · Rest of Asia Pacific，2024 Change | `30,658 4 %` | `f244f1b269` |
| C07 | 欧盟企业调查在2023年，按保加利亚受调查企业口径，云服务采购率为17.5%。 | [Eurostat](<https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20231208-1>)<br>第二段 · Bulgaria | `Bulgaria (17.5%)` | `a721ec214a` |
| C48 | 欧盟企业调查在2023年，按希腊受调查企业口径，云服务采购率为23.6%。 | [Eurostat](<https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20231208-1>)<br>第二段 · Greece | `Greece (23.6%)` | `a721ec214a` |
| C49 | 欧盟企业调查在2023年，按欧盟整体受调查企业口径，云服务采购率为45.2%。 | [Eurostat](<https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20231208-1>)<br>首段 · enterprises purchasing cloud computing services | `45.2%` | `a721ec214a` |
| C85 | 欧盟企业调查在2023年，按芬兰受调查企业口径，云服务采购率为78.3%。 | [Eurostat](<https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20231208-1>)<br>第二段 · Finland | `Finland (78.3%)` | `a721ec214a` |
| C74 | 欧盟旅游住宿在2024年，按国际旅客口径，过夜数同比增速为4.9%。 | [Eurostat](<https://ec.europa.eu/eurostat/en/web/products-eurostat-news/w/ddn-20250304-2>)<br>第 2 段 · international guests | `international guests (+4.9%)` | `60eb94caff` |
| C77 | 欧盟旅游住宿在2024年，按国内旅客口径，过夜数同比增速为-0.1%。 | [Eurostat](<https://ec.europa.eu/eurostat/en/web/products-eurostat-news/w/ddn-20250304-2>)<br>第 2 段 · domestic guests | `decreased (-0.1%` | `60eb94caff` |
| C83 | 欧盟旅游住宿在2024年，按全部旅客口径，过夜数同比增速为2.2%。 | [Eurostat](<https://ec.europa.eu/eurostat/en/web/products-eurostat-news/w/ddn-20250304-2>)<br>第 1 段 · compared with 2023 | `2.2% increase` | `60eb94caff` |
| C18 | Llama 3.1 8B在2024年，按基础版五样本 macro_avg/acc_char口径，MMLU得分为66.7分。 | [Meta](<https://github.com/meta-llama/llama-models/blob/a059b09c423d05633c039e1874581da5f855b044/models/llama3_1/MODEL_CARD.md#L222>) · [原始文件](<https://raw.githubusercontent.com/meta-llama/llama-models/a059b09c423d05633c039e1874581da5f855b044/models/llama3_1/MODEL_CARD.md>)<br>L222–237 · 基础版表，第二个模型列 · 原始 Markdown 的 SHA-256 | `66.7` | `a37da4be5e` |
| C79 | Llama 3.1 8B在2024年，按指令版五样本 macro_avg/acc口径，MMLU得分为69.4分。 | [Meta](<https://github.com/meta-llama/llama-models/blob/a059b09c423d05633c039e1874581da5f855b044/models/llama3_1/MODEL_CARD.md#L472>) · [原始文件](<https://raw.githubusercontent.com/meta-llama/llama-models/a059b09c423d05633c039e1874581da5f855b044/models/llama3_1/MODEL_CARD.md>)<br>L472–487 · 指令版表，第二个模型列 · 原始 Markdown 的 SHA-256 | `69.4` | `a37da4be5e` |
| C86 | Llama 3.1 8B在2024年，按指令版零样本思维链 macro_avg/acc口径，MMLU得分为73.0分。 | [Meta](<https://github.com/meta-llama/llama-models/blob/a059b09c423d05633c039e1874581da5f855b044/models/llama3_1/MODEL_CARD.md#L490>) · [原始文件](<https://raw.githubusercontent.com/meta-llama/llama-models/a059b09c423d05633c039e1874581da5f855b044/models/llama3_1/MODEL_CARD.md>)<br>L490–505 · 指令版表，第二个模型列 · 原始 Markdown 的 SHA-256 | `73.0` | `a37da4be5e` |
| C54 | GSM8K在2021年，按首版测试集约数口径，题目数量为1千道。 | [OpenAI · Grade School Math](<https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/README.md#L15>) · [原始文件](<https://raw.githubusercontent.com/openai/grade-school-math/3101c7d5072418e28b9008a6636bde82a006892c/README.md>)<br>L15 · 测试集，按项目原述千位概数 · 原始 Markdown 的 SHA-256 | `1K test problems` | `27e1676d57` |
| C56 | GSM8K在2021年，按首版训练集约数口径，题目数量为7.5千道。 | [OpenAI · Grade School Math](<https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/README.md#L15>) · [原始文件](<https://raw.githubusercontent.com/openai/grade-school-math/3101c7d5072418e28b9008a6636bde82a006892c/README.md>)<br>L15 · 训练集，按项目原述千位概数 · 原始 Markdown 的 SHA-256 | `7.5K training problems` | `27e1676d57` |
| C80 | GSM8K在2021年，按首版全库约数口径，题目数量为8.5千道。 | [OpenAI · Grade School Math](<https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/README.md#L15>) · [原始文件](<https://raw.githubusercontent.com/openai/grade-school-math/3101c7d5072418e28b9008a6636bde82a006892c/README.md>)<br>L15 · 全库，按项目原述千位概数 · 原始 Markdown 的 SHA-256 | `8.5K` | `27e1676d57` |
| C21 | Stack Overflow在2023年，按该题编程学习者口径，JavaScript使用率为60.51%。 | [Stack Overflow](<https://survey.stackoverflow.co/2023/>)<br>Language · Learning to Code · 4,905 份回答 | `JavaScript 60.51%` | `11b6968aa6` |
| C62 | Stack Overflow在2023年，按该题全部答题者口径，JavaScript使用率为63.61%。 | [Stack Overflow](<https://survey.stackoverflow.co/2023/>)<br>Language · All Respondents · 87,585 份回答 | `JavaScript 63.61%` | `11b6968aa6` |
| C71 | Stack Overflow在2023年，按该题职业开发者口径，JavaScript使用率为65.82%。 | [Stack Overflow](<https://survey.stackoverflow.co/2023/>)<br>Language · Professional Developers · 67,053 份回答 | `JavaScript 65.82%` | `11b6968aa6` |
| C58 | PCT在2023年，按全球当年国际申请的次年三月发布值口径，申请量为272600件。 | [世界知识产权组织](<https://www.wipo.int/pressroom/en/articles/2024/article_0002.html>)<br>PR/2024/914 · Top PCT filers | `272,600 in 2023` | `0bc6ac08c3` |
| C37 | PCT在2024年，按全球当年国际申请的次年三月发布值口径，申请量为273900件。 | [世界知识产权组织](<https://www.wipo.int/pressroom/en/articles/2025/article_0003.html>)<br>PR/2025/934 · Top PCT filers | `273,900` | `049a59cc1d` |
| C68 | PCT在2025年，按全球当年国际申请的次年三月发布值口径，申请量为275900件。 | [世界知识产权组织](<https://www.wipo.int/pressroom/en/articles/2026/article_0003.html>)<br>PR/2026/947 · Top PCT filers | `275,900 in 2025` | `dcc5042bd1` |
| C20 | 中国民航在2024年，按南航集团全部航线口径，旅客运输量为16475.05万人次。 | [中国民用航空局](<https://www.caac.gov.cn/cms_files/filemanager/2113174473/caachistory/XXGK/XXGK/TJSJ/202505/P020250515367555717699.pdf>)<br>一（八）· 第 6 页，PDF 第 8 页及注 4 | `16475.05万人次` | `5c4c40d1cb` |
| C22 | 中国民航在2024年，按中航集团全部航线口径，旅客运输量为15211.18万人次。 | [中国民用航空局](<https://www.caac.gov.cn/cms_files/filemanager/2113174473/caachistory/XXGK/XXGK/TJSJ/202505/P020250515367555717699.pdf>)<br>一（八）· 第 6 页，PDF 第 8 页及注 4 | `15211.18万人次` | `5c4c40d1cb` |
| C23 | 中国民航在2024年，按全行业国际航线口径，旅客运输量为6555.55万人次。 | [中国民用航空局](<https://www.caac.gov.cn/cms_files/filemanager/2113174473/caachistory/XXGK/XXGK/TJSJ/202505/P020250515367555717699.pdf>)<br>一（二）· 第 3 页，PDF 第 5 页及注 3 | `6555.55万人次` | `5c4c40d1cb` |
| C32 | 中国民航在2024年，按全行业国内航线口径，旅客运输量为66465.78万人次。 | [中国民用航空局](<https://www.caac.gov.cn/cms_files/filemanager/2113174473/caachistory/XXGK/XXGK/TJSJ/202505/P020250515367555717699.pdf>)<br>一（二）· 第 3 页，PDF 第 5 页及注 3 | `66465.78万人次` | `5c4c40d1cb` |
| C84 | 中国民航在2024年，按东航集团全部航线口径，旅客运输量为14056.24万人次。 | [中国民用航空局](<https://www.caac.gov.cn/cms_files/filemanager/2113174473/caachistory/XXGK/XXGK/TJSJ/202505/P020250515367555717699.pdf>)<br>一（八）· 第 6 页，PDF 第 8 页及注 4 | `14056.24万人次` | `5c4c40d1cb` |
| C27 | 中国电影在2023年，按全国全年全部影片口径，总票房为549.15亿元。 | [国家电影局](<https://www.chinafilm.gov.cn/xwzx/gzdt/202401/t20240102_825148.html>)<br>电影动态 · 首段国家电影局数据 | `549.15亿元` | `b0882bb4c9` |
| C15 | 中国电影在2024年，按全国全年全部影片口径，总票房为425.02亿元。 | [国家电影局](<https://www.chinafilm.gov.cn/xwzx/gzdt/202501/t20250102_879736.html>)<br>电影动态 · 首段国家电影局数据 | `425.02亿元` | `279aa3c034` |
| C67 | 中国电影在2025年，按全国全年全部影片口径，总票房为518.32亿元。 | [国家电影局](<https://www.chinafilm.gov.cn/xwzx/gzdt/202601/t20260105_944809.html>)<br>电影动态 · 首段全年数据 | `518.32亿元` | `4af503bc9b` |
| C72 | 中国粮食在2022年，按全国全年口径，总产量为68653万吨。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901673.html>)<br>第三项 · 全国粮食总产量 | `68653万吨` | `6fe0cb3e9d` |
| C24 | 中国粮食在2023年，按全国全年口径，总产量为69541万吨。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202312/t20231211_1945417.html>)<br>第三项 · 全国粮食总产量 | `69541万吨` | `8bfd118826` |
| C51 | 中国粮食在2024年，按全国全年口径，总产量为70650万吨。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202412/t20241213_1957744.html>)<br>第三项 · 全国粮食总产量 | `70650万吨` | `2349f76b0b` |
| C42 | 中国居民在2024年，按城镇居民平均数口径，人均可支配收入为54188元。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202501/t20250117_1958325.html>)<br>一、居民收入情况 · 城镇居民 | `54188元` | `f0d52fc5d9` |
| C46 | 中国居民在2024年，按农村居民平均数口径，人均可支配收入为23119元。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202501/t20250117_1958325.html>)<br>一、居民收入情况 · 农村居民 | `23119元` | `f0d52fc5d9` |
| C50 | 中国居民在2024年，按全国居民中位数口径，人均可支配收入为34707元。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202501/t20250117_1958325.html>)<br>一、居民收入情况 · 全国居民中位数 | `34707元` | `f0d52fc5d9` |
| C57 | 中国居民在2024年，按农村居民中位数口径，人均可支配收入为19605元。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202501/t20250117_1958325.html>)<br>一、居民收入情况 · 农村居民中位数 | `19605元` | `f0d52fc5d9` |
| C65 | 中国居民在2024年，按城镇居民中位数口径，人均可支配收入为49302元。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202501/t20250117_1958325.html>)<br>一、居民收入情况 · 城镇居民中位数 | `49302元` | `f0d52fc5d9` |
| C73 | 中国居民在2024年，按全国居民平均数口径，人均可支配收入为41314元。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202501/t20250117_1958325.html>)<br>一、居民收入情况 · 全国居民 | `41314元` | `f0d52fc5d9` |
| C04 | 全国肉类生产在2024年，按羊肉口径，产量同比增速为-2.5%。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html>)<br>二、农业 · 羊肉 | `518万吨，下降2.5%` | `3e732426d3` |
| C06 | 全国肉类生产在2024年，按猪牛羊禽肉合计口径，产量同比增速为0.2%。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html>)<br>二、农业 · 猪牛羊禽肉合计 | `9663万吨，比上年增长0.2%` | `3e732426d3` |
| C35 | 全国肉类生产在2024年，按猪肉口径，产量同比增速为-1.5%。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html>)<br>二、农业 · 猪肉 | `5706万吨，下降1.5%` | `3e732426d3` |
| C70 | 全国肉类生产在2024年，按禽肉口径，产量同比增速为3.8%。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html>)<br>二、农业 · 禽肉 | `2660万吨，增长3.8%` | `3e732426d3` |
| C87 | 全国肉类生产在2024年，按牛肉口径，产量同比增速为3.5%。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html>)<br>二、农业 · 牛肉 | `779万吨，增长3.5%` | `3e732426d3` |
| C61 | 中国粮食在2025年，按全国全年口径，总产量为71488万吨。 | [国家统计局](<https://www.stats.gov.cn/sj/zxfbhjd/202512/t20251212_1962049.html>)<br>第三项 · 全国粮食总产量 | `71488万吨` | `e4493c3260` |
| C39 | 全球可再生能源在2022年，按全球全年发电装机口径，装机净增量为295 GW。 | [国际可再生能源署](<https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2023/Mar/IRENA_-RE_Capacity_Highlights_2023.pdf?rev=a4a69a28b3a444f1b4ff02f6a6664bb4#page=1>)<br>2023 版 PDF 第 1 页 · Renewable power capacity growth | `295 GW` | `32cdba8d36` |
| C31 | 全球可再生能源在2023年，按全球全年发电装机口径，装机净增量为473 GW。 | [国际可再生能源署](<https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2024/Mar/IRENA_RE_Capacity_Highlights_2024.pdf#page=1>)<br>2024 版 PDF 第 1 页 · Renewable power capacity growth | `473 GW` | `a7d942b753` |
| C44 | 全球可再生能源在2024年，按全球全年发电装机口径，装机净增量为585 GW。 | [国际可再生能源署](<https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2025/Mar/IRENA_DAT_RE_Capacity_Highlights_2025.pdf#page=1>)<br>2025 版 PDF 第 1 页 · Renewable power capacity growth | `585 GW` | `b162b5d8bf` |
| C29 | 全球可再生能源在2025年，按全球全年发电装机口径，装机净增量为692 GW。 | [国际可再生能源署](<https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2026/Mar/IRENA_DAT_RE_capacity_highlights_2026.pdf#page=1>)<br>2026 版 PDF 第 2 页 · Renewable power capacity growth，7 月更新 | `692 GW` | `c71bd27d8e` |
| C17 | 全球人口在2024年，按城市居民口径，互联网使用率为83%。 | [国际电信联盟](<https://www.itu.int/itu-d/reports/statistics/2024/11/10/ff24-internet-use-in-urban-and-rural-areas/>)<br>Globally 开头段 · urban dwellers，官方网页直接核对，无下载字节指纹 | `83 per cent of urban dwellers` | 未留存 |
| C38 | 全球人口在2024年，按农村居民口径，互联网使用率为48%。 | [国际电信联盟](<https://www.itu.int/itu-d/reports/statistics/2024/11/10/ff24-internet-use-in-urban-and-rural-areas/>)<br>Globally 开头段 · rural population，官方网页直接核对，无下载字节指纹 | `48 per cent` | 未留存 |
| C03 | 中国移动通信在2024年，按东部地区移动电话用户口径，5G占比为56.6%。 | [工业和信息化部](<https://nmca.miit.gov.cn/zwgk/xysjtj/art/2026/art_8a60770196b347c2adc0183a4957f2ee.html>)<br>五、区域发展情况 · 东部 | `56.6%` | `1b47f727b3` |
| C53 | 中国移动通信在2024年，按年末全国移动电话基站口径，5G占比为33.6%。 | [工业和信息化部](<https://nmca.miit.gov.cn/zwgk/xysjtj/art/2026/art_8a60770196b347c2adc0183a4957f2ee.html>)<br>四、网络基础设施情况 · 移动电话基站 | `占移动电话基站总数达33.6%` | `1b47f727b3` |
| C81 | 中国移动通信在2024年，按年末全国移动电话用户口径，5G占比为56.7%。 | [工业和信息化部](<https://nmca.miit.gov.cn/zwgk/xysjtj/art/2026/art_8a60770196b347c2adc0183a4957f2ee.html>)<br>二、用户发展情况 · 移动电话用户 | `占移动电话用户的56.7%` | `1b47f727b3` |
| C78 | 中国学前教育在2023年，按全国全部幼儿园口径，幼儿园数量为27.44万所。 | [教育部](<https://www.moe.gov.cn/jyb_sjzl/sjzl_fztjgb/202410/t20241024_1159002.html>)<br>二、学前教育 · 第一段 | `27.44万所` | `415b84a952` |
| C76 | 中国学前教育在2024年，按全国全部幼儿园口径，幼儿园数量为25.33万所。 | [教育部](<https://www.moe.gov.cn/jyb_sjzl/sjzl_fztjgb/202506/t20250611_1193760.html>)<br>二、学前教育 · 第一段 | `25.33万所` | `b1048ccae3` |
| C45 | 中国学前教育在2025年，按全国全部幼儿园口径，幼儿园数量为23.19万所。 | [教育部](<https://www.moe.gov.cn/jyb_sjzl/sjzl_fztjgb/202607/t20260706_1442870.html>)<br>二、学前教育 · 第一段 | `23.19万所` | `7babbb129e` |
| C08 | 国内旅游调查在2024年，按全国四季度口径，国内出游人次为13.78亿人次。 | [文化和旅游部](<https://zwgk.mct.gov.cn/zfxxgkml/tjxx/202501/t20250121_958012.html>)<br>分季度看 · 四季度 | `13.78亿` | `3380e958f8` |
| C16 | 国内旅游调查在2024年，按全年农村居民口径，国内出游人次为12.45亿人次。 | [文化和旅游部](<https://zwgk.mct.gov.cn/zfxxgkml/tjxx/202501/t20250121_958012.html>)<br>首段 · 农村居民 | `12.45亿` | `3380e958f8` |
| C19 | 国内旅游调查在2024年，按全年城镇居民口径，国内出游人次为43.70亿人次。 | [文化和旅游部](<https://zwgk.mct.gov.cn/zfxxgkml/tjxx/202501/t20250121_958012.html>)<br>首段 · 城镇居民 | `43.70亿` | `3380e958f8` |
| C26 | 国内旅游调查在2024年，按全国三季度口径，国内出游人次为15.12亿人次。 | [文化和旅游部](<https://zwgk.mct.gov.cn/zfxxgkml/tjxx/202501/t20250121_958012.html>)<br>分季度看 · 三季度 | `15.12亿` | `3380e958f8` |
| C63 | 国内旅游调查在2024年，按全国二季度口径，国内出游人次为13.06亿人次。 | [文化和旅游部](<https://zwgk.mct.gov.cn/zfxxgkml/tjxx/202501/t20250121_958012.html>)<br>分季度看 · 二季度 | `13.06亿` | `3380e958f8` |
| C64 | 国内旅游调查在2024年，按全国全年口径，国内出游人次为56.15亿人次。 | [文化和旅游部](<https://zwgk.mct.gov.cn/zfxxgkml/tjxx/202501/t20250121_958012.html>)<br>首段 · 国内出游人次 | `56.15亿` | `3380e958f8` |
| C66 | 国内旅游调查在2024年，按全国一季度口径，国内出游人次为14.19亿人次。 | [文化和旅游部](<https://zwgk.mct.gov.cn/zfxxgkml/tjxx/202501/t20250121_958012.html>)<br>分季度看 · 一季度 | `14.19亿` | `3380e958f8` |
| C36 | 美国国家公园系统在2024年，按全系统报告单位合计口径，游憩访问量为331863358人次。 | [美国国家公园管理局](<https://irma.nps.gov/DataStore/FileSource/Get/2310175?filename=Statistical+abstract+2024.pdf#page=22>)<br>Statistical Abstract 2024 · 表 2 续表，第 7 页，PDF 第 22 页，2024 栏 | `331,863,358` | `850e9633a9` |
| C47 | 美国国家公园系统在2023年，按全系统报告单位合计口径，游憩访问量为325498646人次。 | [美国国家公园管理局](<https://irma.nps.gov/DataStore/FileSource/Get/2310175?filename=Statistical+abstract+2024.pdf#page=22>)<br>Statistical Abstract 2024 · 表 2 续表，第 7 页，PDF 第 22 页，2023 栏 | `325,498,646` | `850e9633a9` |
| C82 | 美国国家公园系统在2025年，按全系统报告单位合计口径，游憩访问量为323014305人次。 | [美国国家公园管理局](<https://home.nps.gov/orgs/1207/03-13-26-2025-visitation-statsitics.htm>)<br>Visitor Use by the Numbers · recreation visits | `323,014,305` | `e55f3ba598` |
