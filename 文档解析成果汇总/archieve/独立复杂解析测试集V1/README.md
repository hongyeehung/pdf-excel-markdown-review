# 本版文本样本与署名

`dev/` 和 `holdout/` 分别保存当前 DOCX、TXT、Markdown 和 CSV 的人工参考 Markdown 与结构化标注。输入文件和当前解析输出见 `复杂文档/`。

## 公开来源与署名

- Word 原件来自 Steve Canny 等贡献者维护的 python-docx 1.2.0，原件未改动。MIT 声明在样本目录。[许可证](https://github.com/python-openxml/python-docx/blob/e45454602b53e8e572b179ccf1c91093ec9f4ed7/LICENSE)
- TXT 原件由 NOAA NCEI 发布，当前快照标明 3.35，原件未改动。编辑参考仅添加标题标记及定宽文本围栏。[原件](https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt) · [NOAA 使用说明](https://www.noaa.gov/office-education/outreach-communication/faq)
- Markdown 原件由 GitHub Docs 贡献者发布，固定于清单中的提交。评测参考移出 front matter 并保留正文源码。[授权说明](https://github.com/github/docs/blob/main/README.md#license) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- CSV 原件为 USGS ComCat 查询返回的原始字节，完整查询参数见清单。参考将 CSV 单元格另存为 JSON 和 HTML 表格。[数据署名说明](https://www.usgs.gov/information-policies-and-instructions/acknowledging-or-crediting-usgs)
