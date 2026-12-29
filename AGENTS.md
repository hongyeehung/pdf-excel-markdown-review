# 文档解析展示

更新文档解析成果或生成展示 HTML 时，若已安装本机技能 `docparse-review-layout`，也加载该技能。复用 `review/multiformat.html`、`review/multiformat.css` 和 `review/multiformat.js`，以 `文档解析成果汇总/archieve/旧版解析展示/index.html` 为历史参考。主入口是 `文档解析成果汇总/index.html`。

默认「整篇对照」左侧为原件，右侧为可下载完整最终 Markdown，支持预览与源码。按实际区块锚点双向同步滚动，两侧高亮同一区块。「区块划分」左侧原件、右侧解析区块，两侧使用相同编号的可点击框。「GT 对照」在独立标签保留，差异可定位原件或回听对应时间段。更新版本时保留这个布局和交互，并用浏览器验证双向联动、双侧框和下载。
