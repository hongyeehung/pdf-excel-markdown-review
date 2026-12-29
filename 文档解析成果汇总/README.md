# 文档解析成果汇总

当前数据为 V9。打开 [多模态样本索引](index.html)，按分组和格式查看原件、GT Markdown 与 GT JSON。WAV 可在索引页试听，点击一句转写前的时间戳可定位到对应发言。[下载仓库 ZIP](https://github.com/hongyeehung/pdf-excel-markdown-review/archive/refs/heads/main.zip)，解压后在 `文档解析成果汇总/业务链多模态压力样本V9/` 查看原件、Markdown 图片附件和标准答案。

| 路径 | 内容 |
| --- | --- |
| [业务链多模态压力样本V9/](业务链多模态压力样本V9/README.md) | 单文件考点、案例分组、GT 取证范围和首次开发抽查 |
| [开发集](业务链多模态压力样本V9/dev/) | QX71 和 SN28 两个业务案例，各有 DOCX、PDF、XLSX、TXT、Markdown、CSV、WAV |
| [留出集](业务链多模态压力样本V9/holdout/) | VD90 案例的七份原件，整组留出 |
| [样本清单](业务链多模态压力样本V9/manifest.json) | 原件和 GT 相对路径、文件哈希和考点 |
| [结构核验](业务链多模态压力样本V9/结构核验.json) | 七种格式的实际原件结构和定位核验 |
| [版面与图像抽查](业务链多模态压力样本V9/开发案例抽查.json) · [文本抽查](业务链多模态压力样本V9/补充格式开发抽查.json) · [音频抽查](业务链多模态压力样本V9/音频开发抽查.json) | 开发样本的凭证号、区块、字段和音频错例 |

日常解析入口在 [docparse/](../docparse/)，评测代码在 [review/](../review/)。旧版原件、同步对照展示和评测记录见 [历史归档](archieve/README.md)。

## 本地解析

[解析代码与依赖](解析代码/) 随成果汇总提供。项目的命令行用法见 [项目 README](../README.md#转换自己的文件)。
