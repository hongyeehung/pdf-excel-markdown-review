# 文档解析成果

在完整成果包中打开 [复杂文档解析展示](index.html)，用「文档格式」和「样本」下拉菜单选择文件。「整篇对照」左侧显示原件，右侧显示最终 Markdown 的预览或源码。滚动任一侧，另一侧会跟随并高亮对应区块。「区块划分」在原件和解析区块上标出相同编号的框，点击任一侧可定位到另一侧。核对音频时，先选区块，再点「播放选中片段」。

展示页、样本及评测明细随完整成果包提供。需要逐项对照 GT（标准答案）时，从 [评测索引](archieve/README.md) 查找当前样本的标注和评测明细。

## 当前效果

本页展示 13 份样本的最新结果。下表按已标注范围计分。文本格式各有一份开发样本和一份留出样本，音频展示一份句内中英混读开发样本和四段独立英文会议录音。

| 格式 | 开发集表现 | 留出集表现 |
| --- | --- | --- |
| DOCX | 搬运记录表格单元格 F1 为 100%，合并跨度 4/4，正文字符错误率 0%（0/509）。 | Word 网格夹具的表格单元格 F1 为 100%，合并跨度 3/3。 |
| TXT | 剧场日志区块 F1 为 100%，标注文字行保真 22/22。 | NOAA 定宽文档的标注区块命中 14/15，标注文字行保真 80/80。 |
| Markdown | 徒步手册区块 F1 为 100%，标注区块源码保真 12/12。 | GitHub Docs 的标注区块命中 10/10，区块源码保真 10/10，结构及元数据抽验 3/3。 |
| CSV | 环礁台账字段逐格匹配 455/455，物理行区间 65/65。 | USGS 地震目录字段逐格匹配 902/902，物理行区间 41/41。 |
| 音频 | 句内中英混读原始 MER 为 47.9%（23/48），统一 GT 和转写的数字写法后为 17.1%（6/35）。数字值匹配 5/5，F1 为 100%。 | 四段真实会议的合并英文 WER 为 72.3%（219/303），说话人错误率 DER 为 36.9%，重叠检测 F1 为 59.8%。 |

文本指标只覆盖上述样本的标注项。混读错误率 MER 按中文字符和英文词计，英文词错误率 WER 按词计。数字标注包含前导零、正负号和字母编号，来自可控合成录音。音频沿用 Faster Whisper Small 的 V3 配置。 [文本评测明细](archieve/多格式解析评测V1/holdout.json) · [音频开发集](archieve/音频解析复评V3/dev.json) · [音频留出集](archieve/音频解析复评V3/holdout.json)

## 明显问题

- **重叠和远场会议的转写误差最大。** 当前可以标出多位说话人的活动区间，但混合声道仍只生成一条转写。四段会议的 WER 为 42.0%–89.9%，重叠时长召回为 43.1%。说话人定位改善后，整体英文 WER 仍从基线的 66.3% 升至 72.3%。 [会议评测明细](archieve/音频解析复评V3/holdout.json)
- **中英混读仍有词句漏错。** 即使数字都匹配，句内样本归一化后仍有 6 个编辑错误。合成语音的数字成绩还需要真实口音、噪声和多人场景验证。 [混读样本差异](archieve/音频解析复评V3/dev/D06-manual-mode/bilingual/assessment.json)
- **TXT 的分块边界比文字保真更容易出错。** NOAA 样本第 608–620 行的定宽块把下一行说明一并纳入，文字仍完整。DOCX、Markdown 和 CSV 的留出样本各一份，跨页复杂布局、不同 Markdown 方言和 CSV 编码组合仍需补测。 [NOAA 差异明细](archieve/多格式解析评测V1/holdout/H02-noaa-fixed-width/assessment.json)

## 后续优化计划

1. **先改善会议转写。** 在开发集增加真实中英混读、数字密集和重叠发言样本，保留说话人和时间戳标注。对照当前 Small 分别试分段边界、语言提示和重叠段分离，逐段核对漏词和数字误读，同时记录 WER、MER、数字值 F1、DER、重叠 F1 和本机耗时。
2. **补齐文本格式的边界用例。** 先修 TXT 定宽块与说明行的分离，再补 DOCX 跨页表头与合并单元格、Markdown 嵌套结构与方言、CSV 多分隔符和编码组合。分别核对原文区块定位、最终 Markdown 和字段保真。
3. **在开发集定版后再验收。** 冻结解析配置和模型后，在新的独立留出集跑一次。会议按场次和参与者隔离，已查看的样本用于回归。复用现有按区块定位和音频回听功能复查差异。

## 主目录

```text
文档解析成果汇总/
├── README.md     目录说明和运行方式
├── index.html    最新解析结果的离线展示页
├── 复杂文档/     按格式存放原件及最新解析结果
├── 解析代码/     解析模块及依赖清单
└── archieve/    历史样本、标准答案和评测记录
```

## 复杂文档

[复杂文档](复杂文档/) 按输入格式组织，共 13 份样本。

| 文件夹 | 数量 | 内容 |
| --- | ---: | --- |
| [DOCX](复杂文档/DOCX/) | 2 | 博物馆藏品搬运记录与 Word 合并网格夹具，覆盖跨页表格、合并单元格、修订和批注。 |
| [TXT](复杂文档/TXT/) | 2 | 剧场值班日志与 NOAA 定宽文本说明，覆盖混合换行、缩进和定宽表区。 |
| [Markdown](复杂文档/Markdown/) | 2 | 潮间带徒步手册与 GitHub 格式说明，覆盖嵌套列表、代码围栏、表格和链接。 |
| [CSV](复杂文档/CSV/) | 2 | 环礁记录仪台账与 USGS 地震目录快照，覆盖重名列、引号内换行、空值和前导零。 |
| [音频](复杂文档/音频/) | 5 | 一份句内中英混读录音，以及 AMI 和 NOTSOFAR-1 的四段多人会议录音。 |

每个样本都有 `原件/` 和 `解析结果/` 两个文件夹。可用 `原件/` 中的文件名在展示页找到对应样本。

| 路径 | 存放内容 |
| --- | --- |
| `原件/` | 原始输入文件。部分样本附有 `assets/` 图片素材或 `LICENSE.txt` 许可文件。 |
| `解析结果/document.final.md` | 最终转换稿，对应展示页右侧的 Markdown。 |
| `解析结果/document.md` | 解析器生成的常规 Markdown 导出，供核查提取内容。 |
| `解析结果/document.json` | 结构化解析结果，记录区块类型、内容、顺序和关联。根据格式提供段落、行列号或音频时间戳。 |
| `解析结果/media/` 或 `解析结果/assets/` | Markdown 引用的本地图像等资源。含资源的样本会生成这些目录。 |

DOCX、TXT、Markdown 和 CSV 使用当前解析代码重新生成。音频采用音频复评 V3 的最终解析产物，包含一份句内中英混读样本和四段独立会议。DOCX 版式由 LibreOffice 渲染，点击 Word 区块可查看其在原件结构中的位置。

## 解析代码

[解析代码](解析代码/) 包含 [docparse](解析代码/docparse/) 模块及依赖清单。`__main__.py` 是命令行入口，`model.py` 定义区块和导出结构。`word.py` 负责 DOCX，`text_formats.py` 处理 TXT、Markdown 和 CSV，`audio.py` 与 `speech_numbers.py` 负责音频转写和数字规范化。其余模块提供 PDF、Excel 和扫描件解析能力。

| 依赖清单 | 用途 |
| --- | --- |
| [requirements.txt](解析代码/requirements.txt) | 安装文档解析的基础依赖。 |
| [requirements-audio.txt](解析代码/requirements-audio.txt) | 增加音频解码和本地 Faster Whisper 转写依赖。 |
| [requirements-diarization.txt](解析代码/requirements-diarization.txt) | 增加区分说话人和定位其活动时段的依赖。 |

### 运行方式

在成果包的 `解析代码/` 目录运行以下命令。

```sh
python3 -m pip install -r requirements.txt
python3 -m docparse /path/to/document.docx -o /path/to/result
```

音频需安装 `requirements-audio.txt`，可添加 `--audio-model` 指向本地模型。需要说话人活动区间时，安装 `requirements-diarization.txt` 并用 `--diarization-models` 指向本地模型目录。

## archieve

[评测记录](archieve/README.md) 存放当前展示样本对应的 GT、指标明细与公开素材署名。各批次的 `dev/` 和 `holdout/` 对应开发集与留出集。完整历史页面、早期结果和其他批次保留在本地归档。

## 公开原件来源

- [python-docx 合并网格夹具](https://github.com/python-openxml/python-docx/blob/e45454602b53e8e572b179ccf1c91093ec9f4ed7/features/steps/test_files/tbl-cell-access.docx)，保留 MIT 许可。
- [NOAA GHCN-Daily 说明](https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt)、[GitHub Docs 原始 Markdown](https://github.com/github/docs/blob/c6c91df893f788ffb26ce05244a3d8b4b834d699/content/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax.md) 和 [USGS ComCat](https://earthquake.usgs.gov/fdsnws/event/1/) 的查询快照。GitHub Docs 样本采用 CC BY 4.0 许可。
- AMI 和 NOTSOFAR-1 的会议截取位置、标注与许可见 [音频样本说明](archieve/音频解析复评V3/dataset/README.md)。
