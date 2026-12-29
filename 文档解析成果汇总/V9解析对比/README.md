# V9 文档解析与 GT 对比

打开 [离线对比页](../index.html)，选择开发集或留出集，再选格式和样本。

- 整篇对照左侧显示原件，右侧显示最终 Markdown。两侧按区块同步滚动并高亮。右侧可切换预览和源码，也可下载最终 MD。
- 区块划分左右分别显示原件框与解析区块框，点击同编号的框可相互定位。
- GT 对照提供标准答案和最终 Markdown 的左右对比。差异可以定位到原文或对应音频时间段。

本轮配置 9ff87dd2dbc20eef。开发集 14 份先运行，冻结配置后运行留出集 7 份。纯英文走 Parakeet v2，中英混读走 Qwen3-ASR 0.6B。音频指标按转写和时间窗计算，GT 说话人标签用于回听定位。

## 汇总

| 格式 | 指标 | 开发集 | 留出集 |
| --- | --- | ---: | ---: |
| DOCX | 表格字段文字 | 100.0% (1724/1724) | 100.0% (862/862) |
| DOCX | 合并单元格跨度 | 100.0% (1096/1096) | 100.0% (548/548) |
| DOCX | 图内凭证号命中 | 0.0% (0/36) | 0.0% (0/18) |
| PDF | 表格行列尺寸 | 28.6% (4/14) | 28.6% (2/7) |
| PDF | 表格字段文字 | 41.0% (354/864) | 41.0% (177/432) |
| PDF | 图内凭证号命中 | 52.8% (19/36) | 55.6% (10/18) |
| XLSX | 单元格值 | 100.0% (800/800) | 100.0% (400/400) |
| XLSX | 公式及缓存值 | 100.0% (20/20) | 100.0% (10/10) |
| XLSX | 图内凭证号命中 | 47.2% (17/36) | 50.0% (9/18) |
| TXT | 区块 F1 | 71.4% (80/112) | 71.4% (40/56) |
| TXT | 标注文字行保真 | 100.0% (238/238) | 100.0% (119/119) |
| Markdown | 区块 F1 | 96.2% (100/104) | 96.4% (54/56) |
| Markdown | 本地图片附件保留 | 75.0% (6/8) | 75.0% (3/4) |
| CSV | 字段逐格匹配 | 100.0% (2592/2592) | 100.0% (1296/1296) |
| CSV | 物理行区间 | 100.0% (360/360) | 100.0% (180/180) |
| CSV | 分段表头定位 | 0.0% (0/12) | 0.0% (0/6) |
| 音频 | 中文 CER（数字归一） | 4.4% (4/90) | 1.4% (1/70) |
| 音频 | 中英混读 MER（数字归一） | 0.0% (0/35) | 0.0% (0/31) |
| 音频 | 英文 WER（数字归一） | 6.0% (4/67) | — |
| 音频 | 数字值 F1 | 88.0% (22/25) | 60.0% (6/10) |

图内凭证要求完整编号匹配。比较源码时，GT 附加的取证说明也会显示为差异。计分以各格式的结构标注为准。

## 文件位置

- 开发和留出目录按样本整理，含最终 Markdown、解析 JSON、差异 JSON 和正文引用的图片。
- [指标明细](summary.json) 记录各样本的分子和分母。
- dev.json、holdout.json 和 frozen.json 记录配置和冻结状态。

## 样本输出

| 样本 | 分组 | Markdown | 评测 |
| --- | --- | --- | --- |
| QX71-DOCX | 开发 | [解析稿](dev/QX71-DOCX/document.final.md) | [差异](dev/QX71-DOCX/assessment.json) |
| QX71-PDF | 开发 | [解析稿](dev/QX71-PDF/document.final.md) | [差异](dev/QX71-PDF/assessment.json) |
| QX71-XLSX | 开发 | [解析稿](dev/QX71-XLSX/document.final.md) | [差异](dev/QX71-XLSX/assessment.json) |
| QX71-TXT | 开发 | [解析稿](dev/QX71-TXT/document.final.md) | [差异](dev/QX71-TXT/assessment.json) |
| QX71-MD | 开发 | [解析稿](dev/QX71-MD/document.final.md) | [差异](dev/QX71-MD/assessment.json) |
| QX71-CSV | 开发 | [解析稿](dev/QX71-CSV/document.final.md) | [差异](dev/QX71-CSV/assessment.json) |
| QX71-Audio | 开发 | [解析稿](dev/QX71-Audio/document.final.md) | [差异](dev/QX71-Audio/assessment.json) |
| SN28-DOCX | 开发 | [解析稿](dev/SN28-DOCX/document.final.md) | [差异](dev/SN28-DOCX/assessment.json) |
| SN28-PDF | 开发 | [解析稿](dev/SN28-PDF/document.final.md) | [差异](dev/SN28-PDF/assessment.json) |
| SN28-XLSX | 开发 | [解析稿](dev/SN28-XLSX/document.final.md) | [差异](dev/SN28-XLSX/assessment.json) |
| SN28-TXT | 开发 | [解析稿](dev/SN28-TXT/document.final.md) | [差异](dev/SN28-TXT/assessment.json) |
| SN28-MD | 开发 | [解析稿](dev/SN28-MD/document.final.md) | [差异](dev/SN28-MD/assessment.json) |
| SN28-CSV | 开发 | [解析稿](dev/SN28-CSV/document.final.md) | [差异](dev/SN28-CSV/assessment.json) |
| SN28-Audio | 开发 | [解析稿](dev/SN28-Audio/document.final.md) | [差异](dev/SN28-Audio/assessment.json) |
| VD90-DOCX | 留出 | [解析稿](holdout/VD90-DOCX/document.final.md) | [差异](holdout/VD90-DOCX/assessment.json) |
| VD90-PDF | 留出 | [解析稿](holdout/VD90-PDF/document.final.md) | [差异](holdout/VD90-PDF/assessment.json) |
| VD90-XLSX | 留出 | [解析稿](holdout/VD90-XLSX/document.final.md) | [差异](holdout/VD90-XLSX/assessment.json) |
| VD90-TXT | 留出 | [解析稿](holdout/VD90-TXT/document.final.md) | [差异](holdout/VD90-TXT/assessment.json) |
| VD90-MD | 留出 | [解析稿](holdout/VD90-MD/document.final.md) | [差异](holdout/VD90-MD/assessment.json) |
| VD90-CSV | 留出 | [解析稿](holdout/VD90-CSV/document.final.md) | [差异](holdout/VD90-CSV/assessment.json) |
| VD90-Audio | 留出 | [解析稿](holdout/VD90-Audio/document.final.md) | [差异](holdout/VD90-Audio/assessment.json) |
