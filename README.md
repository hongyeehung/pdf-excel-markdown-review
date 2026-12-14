# PDF 和 Excel 转 Markdown

将 PDF、XLSX 和 XLSM 转成 Markdown，并保存图片和可回查位置的 JSON。支持扫描表格、合并单元格和 Excel 图片。

## 打开完整演示

在 [Releases](https://github.com/hongyeehung/pdf-excel-markdown-review/releases) 下载 `index.html`，用浏览器离线打开。可以逐页对比原文件和 Markdown，切换三种解析方法，跳转到标红页面，查看修改前后的 9 组错例。页面包含 141 页 PDF 和 2 个 Excel 工作表，分数只覆盖已标注范围。

## 转换自己的文件

需要 Python 3.11 或更新版本。使用文字识别时，将 Tesseract 加入 `PATH` 并安装 `chi_sim` 与 `eng` 语言包。

```sh
python3 -m pip install -r requirements.txt
python3 -m docparse input.pdf -o output/my-pdf
python3 -m docparse input.xlsx -o output/my-workbook
```

每次转换输出 `document.md`、`document.json` 以及按需生成的 `media/`。只读取原生文字和结构时加 `--no-ocr`，处理英语文档可加 `--ocr-languages eng`。

## 代码目录

- `docparse/` 是解析与导出代码。
- `review/` 是 HTML 展示的页面、样式、交互和打包代码。使用 `review/build.py` 从原始样本及 benchmark 输出重建演示时，需要 `openpyxl`、Node.js 和 Marked，并通过 `REVIEW_MARKED_MODULE` 指定 Marked 的 ES module 文件位置。
