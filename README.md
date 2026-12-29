# 多格式文档解析与 Markdown 导出

项目包含文档解析代码、七格式多模态压力样本和离线评测成果。

## 最新 V9 文档解析结果

V9 覆盖七种格式和 21 份原件，包含 14 份开发样本和按案例留出的 7 份样本。每份保留最终 Markdown、结构化 JSON、标准答案和差异定位。

1. [下载仓库 ZIP](https://github.com/hongyeehung/pdf-excel-markdown-review/archive/refs/heads/main.zip) 或克隆仓库。保留完整目录，用本地浏览器打开 [文档解析成果汇总/index.html](文档解析成果汇总/index.html)。
2. 默认「整篇对照」左侧为原件，右侧为最终 Markdown。两侧按对应区块双向同步滚动并高亮。右侧可切换预览和源码，也可下载最终 MD。
3. 「区块划分」在原件和解析区块上画出同编号的框，点击任一侧可定位对应框。「GT 对照」用于核对最终 Markdown 与标准答案。差异列表可定位原文或回听音频片段。

[指标和逐份 Markdown](文档解析成果汇总/V9解析对比/README.md) · [原件与标准答案索引](文档解析成果汇总/样本索引.html) · [历史归档](文档解析成果汇总/archieve/README.md)

展示沿用 [多格式模板](review/multiformat.html) 及同目录样式、脚本。后续更新遵循 [项目展示约定](AGENTS.md)。

## PDF 和 Excel 历史演示

下载 `index.html` 后用浏览器离线打开。演示包含 141 页 PDF 和 2 个 Excel 工作表，支持逐页查看全部分区、按区块查看 Markdown、切换三种解析方法和定位原有 9 组错例。 [下载 PDF 和 Excel 演示 HTML](https://github.com/hongyeehung/pdf-excel-markdown-review/releases/latest/download/index.html)

## 12 月 16 日整份 Markdown 对照

- 五份样本均可预览并下载整份 Markdown。对照区位于转换流程说明之前，默认展示 SAP，可切换文件。左侧渲染，右侧源码，两侧随段落、图片及表格行同步滚动。高亮位于栏标题下方，查看长表时可保留上下文。
- 整份导出按正文位置和标题边界合并续行，并沿已识别的续表关系拼接表格。上一页的合并格延续到下一页时，延长原格的行跨度。第 12 页开头两列接回第 9 页的「墨盒-40」和「半成品-2」。
- SAP 第 2–23 页拼成一张 563 行的表。该表 1,741 个单元格的文字、行列位置及合并范围与参考答案一致。逐页视图继续提供区块和错误回查。

## 扫描正文合并与表格归属

- 扫描页将同栏连续的 OCR 行合成段落。画册第 2 页由 34 个文字区合为 19 个，JSON 保留原始行的文字和位置。
- 用并排表格之间的留白确认栏界。画册第 21 页先导出左侧胶体铅酸电池小节，再导出右侧磷酸铁锂电池小节。表题紧邻对应表格，展示页可从单区 Markdown 跳转到表题和所属产品小节。
- 已重跑原有 5 份样本。压力台的并排表也调整为先左后右，画册和压力台的表格内容逐项一致。原有标注范围综合 F1 为 99.7%。
- HTML 新增 TT。按每份文件三次实测的中位数求和，5 份合计 40.42 秒，计时到 Markdown、JSON 和图片写完。OCR 继续使用 Tesseract。

## 12 月 15 日画册分区优化

扫描页先恢复表格，再在表区和已有图片区之外补找照片与产品图。新增对低饱和度、灰度纹理和窄留白的判断。画册第 2 页可看到找回的接待区照片，第 10 页可对照组件图和参数表。

- 画册抽查 16 处参考图区，预测框与参考框的交并比至少为 50% 才算命中。命中数从 **4/16** 提升到 **13/16**。
- 重跑了画册、K25、SAP、压力台和 Excel 收货单。画册的 26 张表、838 个单元格及已有文字块逐项一致。其余 4 份 Markdown 与 JSON 完全一致。既有标注范围的整体 F1 为 **99.7%**。
- 第 3 页证书拼图仍只圈到局部，第 10 页性能曲线和第 16 页外形线稿仍漏框。

## 转换自己的文件

需要 Python 3.11 或更新版本。使用文字识别时，将 Tesseract 加入 `PATH` 并安装 `chi_sim` 与 `eng` 语言包。

```sh
python3 -m pip install -r requirements.txt
python3 -m docparse input.pdf -o output/my-pdf
python3 -m docparse input.xlsx -o output/my-workbook
```

每次转换输出逐页的 `document.md`、按整份文件组织的 `document.final.md`、`document.json` 以及按需生成的 `media/`。只读取原生文字和结构时加 `--no-ocr`，处理英语文档可加 `--ocr-languages eng`。

## 代码目录

- `docparse/` 是解析与导出代码。
- `review/` 是 HTML 展示的页面、样式、交互和打包代码。重建演示需要工作区中的原始样本和 benchmark 输出。安装 `requirements-dev.txt` 和 Node.js 20 或更新版本后，运行 `npm ci --prefix review`，再运行 `python3 -m review.build --standalone output/index.html`。已有 Marked 安装可用 `REVIEW_MARKED_MODULE` 指定其 ES 模块文件。
