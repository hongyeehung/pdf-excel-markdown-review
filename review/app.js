"use strict";

const data = window.REVIEW_DATA;
const $ = (name) => document.getElementById(name);
const families = { native: "文字版 PDF", scan: "扫描 PDF", xlsx: "Excel" };
const revisionAvailable = Boolean(data.reviewScope && data.metrics.hybrid && data.metrics.optimized);
const state = { item: data.default, method: Object.keys(data.metrics)[0], scope: "all", section: 0, issue: 0, cell: null,
  raw: false, zoom: false, stage: "layout", region: 0 };
const regionKinds = {
  paragraph: "正文", heading: "标题", table: "表格", figure: "图片", drawing: "绘图",
  caption: "图题", footnote: "脚注", running_header: "重复页眉", running_footer: "重复页脚",
};
const regionSymbols = {
  paragraph: "文", heading: "题", table: "表", figure: "图", drawing: "图",
  caption: "图题", footnote: "注", running_header: "页眉", running_footer: "页脚",
};
const regionStatuses = { pending: "待核对", ok: "标注项通过", error: "有标注错误" };
const layoutColumns = { left: "左栏", right: "右栏", spanning: "跨栏" };
const regionMethods = {
  native_text: "读取 PDF 文字层", page_ocr: "整页 Tesseract 识别", raster_image: "读取原页图片",
  raster_graphic_region: "按像素分出图块", raster_visual_region: "在表区和已有图片区之外补找图块",
  vector_geometry: "识别矢量图区域", ruled_grid: "按表格线分区", raster_rules_and_crop_ocr: "按框线找表后裁切识别",
  raster_aligned_text: "按文字对齐恢复无框表", repeated_grid_header: "识别重复页眉", excel_rich_value: "读取单元格内图片",
  occupied_grid: "按 Excel 非空单元格分区", drawingml: "读取 Excel 图片锚点",
};
const activeItem = () => data.items.find((item) => item.id === state.item);
const activePage = () => activeItem().methods[state.method][state.section];
const percent = (value) => value == null ? "—" : (100 * value).toFixed(1) + "%";
const seconds = (value) => value.toFixed(2) + " 秒";
const pageErrors = (page, scoredOnly = false) => page.cases.filter(c => c.state === "error" && (!scoredOnly || c.impact)).length;
const differenceCount = (item, scoredOnly = false, method = state.method) => item.methods[method]
  .reduce((total, page) => total + pageErrors(page, scoredOnly), 0);
const assetUrl = (path) => window.REVIEW_ASSETS?.[path] || path;
const resolveMedia = (html) => html.replace(/(src|href)="(assets\/[^"]+)"/g,
  (_, attribute, path) => `${attribute}="${assetUrl(path)}"${attribute === "href" && window.REVIEW_ASSETS
    ? ` download="${path.split("/").at(-1)}"` : ""}`);

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, className, action) {
  const node = el("button", text, className);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function link(text, url) {
  const node = el("a", text);
  node.href = assetUrl(url);
  node.download = url.split("/").at(-1);
  return node;
}

function renderMetrics(cards) {
  $("scores").replaceChildren(...cards.map(([label, value, meta, key]) => {
    const card = el("div", undefined, "metric " + (key || ""));
    card.append(el("div", label, "metric-name"), el("div", value, "metric-value"),
      el("div", meta, "metric-meta"));
    return card;
  }));
}

function metrics() {
  const run = data.metrics[state.method];
  const score = state.scope === "sample" ? run.samples[state.item] : run.groups[state.scope];
  let summary;
  if (data.reviewScope) {
    const selected = data.items.filter((item) =>
      state.scope === "all" || state.scope === item.family || (state.scope === "sample" && state.item === item.id));
    const differences = selected.reduce((sum, item) => sum + differenceCount(item, true), 0);
    summary = state.scope === "sample" ? data.reviewScope[state.item].summary
      : `${score.samples} 个旧案例 · 标注范围内 ${differences} 组影响分数的差异`;
    $("coverage-list").replaceChildren(...selected.map((item) => {
      const scope = data.reviewScope[item.id];
      return el("li", item.title + " · " + scope.summary);
    }));
  } else {
    summary = state.scope === "sample" && !score ? "历史案例 · 见文档下方独立口径"
      : `${score.samples} 份新样本 · 分母可在量化明细中核对`;
  }
  $("score-scope").textContent = summary;
  const cards = [
    ["整体得分", score?.macro, "正文、表格和图片得分的平均值", "overall"],
    ["正文文字", score?.body?.f1, null, "body"],
    ["表格还原", score?.table?.f1, null, "table"],
    ["图片位置", score?.image?.f1, null, "image"],
  ];
  renderMetrics(cards.map(([label, value, meta, key]) => {
    const result = score?.[key];
    return [label, percent(value), meta || (result?.f1 == null ? "当前范围没有可计分内容"
      : `F1 · 对上 ${result.matched} / 应有 ${result.expected} · 导出 ${result.predicted}`), key];
  }));
  $("diagnostics").replaceChildren(...[
    ["找到的表格", "table_regions"], ["跨页表链接", "continuation"], ["叠放图片顺序", "layer_order"],
  ].map(([label, key]) => {
    const m = score?.[key];
    return el("span", `${label} ${m?.expected ? m.matched + "/" + m.expected : "—"}`, "diagnostic");
  }));
}

function renderTiming() {
  if (!data.timing) return;
  const { files, paragraph_audit: audit } = data.timing;
  const total = files.reduce((sum, file) => sum + file.after, 0);
  $("timing-total").textContent = ` · 5 份合计 ${seconds(total)}`;
  $("timing-rows").replaceChildren(...files.map(file => {
    const row = el("tr");
    const label = el("th", file.title);
    label.scope = "row";
    row.append(label, el("td", file.size), el("td", seconds(file.before)), el("td", seconds(file.after)));
    return row;
  }));
  $("timing").hidden = false;
  if (audit) {
    const note = $("paragraph-audit");
    note.textContent = `画册第 2 页文字区从 ${audit.before} 个合并为 ${audit.after} 个。「Service」的三行说明现在是一个区块，旁边「Professional」的四行说明是另一区块。`;
    note.hidden = false;
  }
}

function files() {
  $("file-count").textContent = String(data.items.length);
  const sidebar = $("file-list");
  sidebar.replaceChildren();
  for (const [synthetic, label] of [[true, "新建样本"], [false, "已有样本"]]) {
    const list = data.items.filter((item) => item.synthetic === synthetic);
    if (!list.length) continue;
    const group = el("section", undefined, "file-group" + (synthetic ? " new-tests" : ""));
    const entries = el("div", undefined, "group-files");
    group.append(el("h3", `${label} · ${list.length}`, "group-label"), entries);
    sidebar.append(group);
    for (const row of list) {
      const node = button(row.title, "file", () => {
        Object.assign(state, { item: row.id, section: 0, issue: 0, cell: null, region: 0, zoom: false });
        if (state.stage === "fragment") state.stage = "layout";
        $("page-picker").open = false;
        refresh(true);
      });
      node.setAttribute("aria-current", String(row.id === state.item));
      const pages = row.methods[state.method];
      const errors = pages.filter(page => pageErrors(page)).length;
      const sheet = row.family === "xlsx";
      const summary = el("small", `${families[row.family]} · ${pages.length} ${sheet ? "个工作表" : "页"}`);
      if (errors) summary.append(el("span", ` · ${errors} ${sheet ? "个错误表" : "页有错误"}`, "file-error"));
      node.append(summary);
      entries.append(node);
    }
  }
}

function pageNavigation(item) {
  const pages = item.methods[state.method];
  const sheet = item.family === "xlsx";
  const errors = [];
  $("section-label").textContent = sheet ? "工作表" : "页码";
  $("previous-page").textContent = sheet ? "上一表" : "上一页";
  $("next-page").textContent = sheet ? "下一表" : "下一页";
  $("previous-page").disabled = state.section === 0;
  $("next-page").disabled = state.section === pages.length - 1;
  $("page-total").textContent = sheet ? `共 ${pages.length} 个工作表` : `共 ${pages.length} 页`;
  $("error-page-label").textContent = sheet ? "有错误的工作表" : "有错误的页";
  $("page-picker-label").textContent = sheet ? "展开全部工作表" : "展开全部页码";
  const options = [];
  const buttons = pages.map((page, index) => {
    const count = pageErrors(page);
    const description = page.label + (count ? ` · ${count} 组错误` : "");
    options.push(new Option(description, index));
    const jump = button(sheet ? page.label : String(index + 1), "page-button" + (count ? " error" : ""), () => showSection(index));
    jump.setAttribute("aria-current", String(index === state.section));
    jump.setAttribute("aria-label", description);
    jump.title = description;
    if (count) {
      const error = button(description, "page-button error", () => showSection(index));
      error.setAttribute("aria-current", String(index === state.section));
      errors.push(error);
    }
    return jump;
  });
  $("section").replaceChildren(...options);
  $("section").selectedIndex = state.section;
  $("page-list").replaceChildren(...buttons);
  $("error-page-list").replaceChildren(...errors);
  $("error-pages").hidden = !errors.length;
}

function updateHeading(item, page) {
  $("doc-kind").textContent = `${families[item.family]} · ${item.synthetic ? "新建样本" : "已有样本"}`;
  $("doc-title").textContent = item.title;
  $("doc-description").textContent = item.synthetic ? item.description : item.filename;
  const timing = state.method === "optimized" && data.timing?.files.find(file => file.id === item.id);
  if (timing) $("doc-description").append(` · TT ${seconds(timing.after)}`);
  $("workspace").querySelector(".review").classList.toggle("has-page-error", Boolean(pageErrors(page)));
  const buttons = [];
  if (item.download) buttons.push(link("源文件", item.download));
  buttons.push(link(item.family === "xlsx" ? "本表 Markdown" : "本页 Markdown", page.markdown));
  if (item.final?.[state.method]) buttons.push(button("看整份 Markdown", "quiet", openFinalDocument));
  const continued = page.layout.regions.filter(region => region.previousTable || region.nextTable);
  for (const region of continued) {
    const label = continued.length === 1 ? "查看跨页整表" : `查看第 ${page.layout.regions.indexOf(region) + 1} 区整表`;
    buttons.push(button(label, "quiet", () => openContinuedTable(region)));
  }
  if (item.gt) buttons.push(link("GT Markdown", item.gt));
  if (item.gtJson) buttons.push(link("GT JSON", item.gtJson));
  $("downloads").replaceChildren(...buttons);
  pageNavigation(item);

  let note = "";
  if (data.reviewScope && page.reviewed) {
    const scope = data.reviewScope[item.id];
    const covered = [["正文", "body"], ["表格", "table"], ["图片", "image"], ["续接", "continuation"]]
      .filter(([, key]) => scope[key]).map(([label, key]) => label + " " + scope[key]);
    note = "这份文件只核对以下范围 · " + covered.join(" / ");
  } else if (!data.reviewScope && item.id === "catalog" && data.catalogDiagnostic) {
    const [full, crop, total] = data.catalogDiagnostic;
    note = `画册专项 · 同一批已标注数字单元格，整页 OCR ${full}/${total}，裁块 OCR ${crop}/${total}。下方充电电压是另一个独立核对案例。`;
  } else if (!data.reviewScope && item.id === "sap" && data.sapDiagnostic && state.method === "hybrid") {
    const [cer, correct, total] = data.sapDiagnostic;
    note = `原始 GT 专项 · 整份 SAP 正文字符错误率 ${percent(cer)}，表格文字命中 ${correct}/${total}。`;
  }
  $("legacy-note").hidden = !note;
  $("legacy-note").textContent = note;
}

function issueButtons(page) {
  const errors = pageErrors(page);
  $("issue-summary").textContent = errors ? `已定位 ${errors} 组错误`
    : (page.reviewed ? "已核对的范围内未发现错误" : "尚未逐项核对");
  $("issue-list").replaceChildren(...page.cases.map((issue, i) => {
    const label = issue.title;
    const b = button(`${i + 1} · ${label}`, "issue-chip " + issue.state, () => selectIssue(i));
    b.setAttribute("aria-pressed", String(i === state.issue));
    b.title = issue.title;
    return b;
  }));
  const children = page.cases[state.issue]?.children || [];
  const details = $("issue-cells");
  details.hidden = !children.length;
  details.open = false;
  $("issue-cell-summary").textContent = `逐项查看 ${children.length} 个单元格`;
  $("issue-cell-list").replaceChildren(...children.map((entry, i) => {
    const mark = button(entry.title, "issue-chip", () => {
      state.cell = i;
      for (const [index, chip] of [...$("issue-cell-list").children].entries()) {
        chip.setAttribute("aria-pressed", String(index === i));
      }
      focusIssue(true);
    });
    mark.setAttribute("aria-pressed", "false");
    return mark;
  }));
}

function positionMark(mark, { bbox, width, height }) {
  const [x, y, right, bottom] = bbox;
  Object.assign(mark.style, {
    left: x * 100 / width + "%", top: y * 100 / height + "%",
    width: (right - x) * 100 / width + "%", height: (bottom - y) * 100 / height + "%",
  });
}

function regionName(region) {
  if (region.embedded) return "单元格内图片";
  if (region.layer !== undefined) return "浮动图片";
  return regionKinds[region.kind] || "区块";
}

function regionTone(region) {
  if (region.kind === "table") return "table-region";
  if (region.kind === "figure" || region.kind === "drawing") return "figure-region";
  if (region.omittedText !== undefined) return "excluded-region";
  return "text-region";
}

function sheetPosition(address) {
  const match = /^([A-Z]+)(\d+)$/.exec(address);
  if (!match) return null;
  const column = [...match[1]].reduce((value, letter) => value * 26 + letter.charCodeAt(0) - 64, 0);
  return [Number(match[2]), column];
}

function sheetRegionBounds(sheet, region) {
  const floated = region.layer !== undefined && [...sheet.querySelectorAll(".floating-picture")]
    .find(image => image.dataset.label === region.label);
  let matches;
  if (floated) matches = [floated];
  else {
    const [first, last = first] = (region.range || region.address || "").split(":");
    const start = sheetPosition(first);
    const end = sheetPosition(last);
    if (!start || !end) return null;
    matches = [...sheet.querySelectorAll("[data-cell]")].filter(cell => {
      const [row, col] = sheetPosition(cell.dataset.cell);
      return row >= start[0] && row <= end[0] && col >= start[1] && col <= end[1];
    });
  }
  if (!matches.length) return null;
  const canvas = sheet.getBoundingClientRect();
  const cells = matches.map(cell => cell.getBoundingClientRect());
  const x = Math.min(...cells.map(cell => cell.left)) - canvas.left;
  const y = Math.min(...cells.map(cell => cell.top)) - canvas.top;
  return [x, y, Math.max(...cells.map(cell => cell.right)) - canvas.left,
    Math.max(...cells.map(cell => cell.bottom)) - canvas.top];
}

function positionSheetMark(mark, [x, y, right, bottom]) {
  Object.assign(mark.style, { left: `${x}px`, top: `${y}px`, width: `${right - x}px`, height: `${bottom - y}px` });
}

function regionCases(page, region) {
  return page.cases.filter(({ target, source }) => (
    target.anchor === region.id || target.related?.includes(region.id) ||
    (region.embedded && target.anchor === region.embedded.table && target.row === region.embedded.row && target.col === region.embedded.col) ||
    (source.cell && source.cell === region.address)
  ));
}

function regionStatus(cases) {
  if (cases.some(issue => issue.state === "error")) return "error";
  if (cases.some(issue => issue.state === "ok")) return "ok";
  return "pending";
}

function regionLabel(region, index, status) {
  return [`第 ${index + 1} 区`, layoutColumns[region.column], regionName(region), regionStatuses[status]].filter(Boolean).join(" · ");
}

function regionReferences(page, region) {
  return [["表题", region.tableTitle], ["对应表格", region.titledTable], ["所属小节", region.sectionOwner]]
    .filter(([, id]) => id)
    .map(([role, id]) => [role, page.layout.regions.findIndex(item => item.id === id)])
    .filter(([, index]) => index >= 0);
}

function addRegionMarks(canvas, page) {
  const { width, height, regions } = page.layout;
  const marks = regions.map((region, index) => ({ region, index,
    bbox: page.source ? region.bbox : sheetRegionBounds(canvas, region) })).filter(mark => mark.bbox);
  const area = ([x, y, right, bottom]) => (right - x) * (bottom - y);
  marks.sort((a, b) => area(b.bbox) - area(a.bbox));
  for (const { region, index, bbox } of marks) {
    const status = regionStatus(regionCases(page, region));
    const mark = button(undefined, `region-mark ${regionTone(region)}`, () => selectRegion(index));
    mark.dataset.region = index;
    mark.dataset.status = status;
    mark.setAttribute("aria-label", regionLabel(region, index, status));
    mark.title = mark.getAttribute("aria-label");
    const badge = el("span", `${index + 1} ${regionSymbols[region.kind] || "区"}`, "region-badge");
    if (status !== "pending") {
      badge.append(el("span", status === "ok" ? "✓" : "!", `region-verdict ${status}`));
    }
    mark.append(badge);
    if (page.source) positionMark(mark, { bbox, width, height });
    else positionSheetMark(mark, bbox);
    canvas.append(mark);
  }
  if (state.stage === "page" && page.source) return;
  for (const [index, issue] of page.cases.entries()) {
    const bounds = page.source ? issue.source.bbox : sheetRegionBounds(canvas, { address: issue.source.cell,
      label: issue.source.label, layer: issue.source.label == null ? undefined : true });
    if (!bounds) continue;
    const missingTable = issue.type === "缺失表格";
    const mark = el("div", undefined, `review-reference ${issue.state}${missingTable ? " partition-reference" : ""}`);
    mark.dataset.issue = index;
    mark.setAttribute("aria-hidden", "true");
    mark.append(el("span", missingTable ? "漏分的表格" : `${issue.state === "ok" ? "对" : "错"}${index + 1}`));
    if (page.source) positionMark(mark, issue.source);
    else positionSheetMark(mark, bounds);
    canvas.append(mark);
  }
}

function sourceView(page) {
  const root = $("source-body");
  if (!page.source) {
    root.innerHTML = resolveMedia(page.worksheet);
    const sheet = root.querySelector(".sheet-canvas");
    for (const image of sheet.querySelectorAll(".floating-picture")) {
      const cell = sheet.querySelector(`[data-cell="${CSS.escape(image.dataset.drawingCell)}"]`);
      const layer = Number(image.dataset.layer);
      image.style.left = `${cell ? cell.offsetLeft + (layer % 2) * 16 : 145}px`;
      image.style.top = `${cell ? cell.offsetTop + (layer % 2) * 9 : 280}px`;
      image.style.zIndex = String(layer + 1);
    }
    $("zoom").hidden = true;
    addRegionMarks(sheet, page);
    Promise.allSettled([...sheet.querySelectorAll("img")].map(image => image.decode())).then(() => {
      if (!sheet.isConnected) return;
      sheet.querySelectorAll(".region-mark,.review-reference").forEach(mark => mark.remove());
      addRegionMarks(sheet, page);
      if (state.stage === "page") focusIssue(false);
      else focusRegion(state.stage === "fragment");
    });
    return;
  }
  $("zoom").hidden = false;
  $("zoom").textContent = state.zoom ? "适应宽度" : "放大源页";
  const canvas = el("div", undefined, "page-canvas" + (state.zoom ? " zoomed" : ""));
  const img = el("img");
  img.src = assetUrl(page.source);
  img.alt = page.label + "源文件";
  img.addEventListener("load", () => {
    if (!img.isConnected) return;
    if (state.stage === "page") focusIssue(false);
    else focusRegion(state.stage === "fragment");
  }, { once: true });
  canvas.append(img);
  addRegionMarks(canvas, page);
  if (state.stage !== "page") {
    root.replaceChildren(canvas);
    return;
  }
  for (const [index, issue] of page.cases.entries()) {
    if (!issue.source.bbox) continue;
    const mark = button(undefined, "source-mark " + issue.state + (issue.fullPage ? " full-page" : ""),
      () => selectIssue(index));
    mark.dataset.issue = index;
    mark.setAttribute("aria-label", issue.title);
    positionMark(mark, issue.source);
    canvas.append(mark);
  }
  root.replaceChildren(canvas);
}

function stageControls(page) {
  const { regions, route } = page.layout;
  for (const option of document.querySelectorAll("[data-stage]")) {
    option.setAttribute("aria-pressed", String(option.dataset.stage === state.stage));
  }
  $("output-title").textContent = { layout: "代码实际划出的区域", fragment: "选中分区的 Markdown", page: "转出的整页 Markdown" }[state.stage];
  $("markdown-modes").hidden = state.stage === "layout";
  $("region-navigation").hidden = state.stage !== "fragment" || !regions.length;
  $("issue-details").hidden = state.stage !== "page";
  $("issue-cells").hidden = state.stage !== "page" || !page.cases[state.issue]?.children?.length;
  if (state.stage === "fragment" && regions.length) {
    $("region-select").replaceChildren(...regions.map((region, i) => new Option(`${i + 1}. ${regionName(region)}`, i)));
    $("region-select").selectedIndex = state.region;
    $("previous-region").disabled = state.region === 0;
    $("next-region").disabled = state.region >= regions.length - 1;
  }
  const routes = { native: "PDF 文字层", page_ocr: "扫描页", spreadsheet: "Excel 原生网格" };
  const graphics = regions.some(region => region.method === "raster_graphic_region");
  const supplements = regions.some(region => region.method === "raster_visual_region");
  const paragraphs = regions.some(region => region.ocr_line_count > 1);
  const hasColumns = regions.some(region => region.column);
  const scanLayout = supplements ? "避开表格和已有图片区补找图块。补找的图区保留原有文字输出。"
    : graphics ? "先分出图块，再重新识别剩余文字。" : "先用 OCR 找字，再按文字位置或框线划分。";
  const explanation = {
    layout: route === "page_ocr" ? scanLayout + (paragraphs ? " 同栏连续文字已按段合并。" : "") + " 点编号框或右侧列表看对应输出。"
      : "左侧编号框来自实际解析结果。点一个框或右侧一行，就能看该区输出。",
    fragment: "左侧显示选中的原区块，右侧显示它写进成品的内容。可以逐区浏览或查看纯文本。",
    page: "左右使用相同的区块编号。点任一编号可查看该区的原文件位置和 Markdown。",
  }[state.stage];
  const order = hasColumns ? " 并排区域先左后右，表题和对应表格相邻。" : "";
  $("stage-note").textContent = `${routes[route] || route} · ${explanation}${order}`;
}

function regionList(root, page) {
  const regions = page.layout.regions;
  const tables = regions.filter(region => region.kind === "table").length;
  const images = regions.filter(region => region.kind === "figure" || region.kind === "drawing").length;
  const missing = page.cases.filter(issue => issue.type === "缺失表格").length;
  const summary = el("div", undefined, "region-summary");
  summary.append(el("strong", `本页 ${regions.length} 个区块 · ${tables} 张表 · ${images} 处图形`));
  if (missing) summary.append(el("p", `标注确认有 ${missing} 张表没被划成表区，左侧红色虚线标明范围。`, "partition-alert"));
  if (!regions.length) summary.append(el("p", "此页没有留下可展示的解析区块。", "subtle"));
  const list = el("ol", undefined, "region-list");
  const counts = { ok: 0, error: 0, pending: 0 };
  for (const [i, region] of regions.entries()) {
    const entry = el("li");
    const entryButton = button(undefined, "region-entry", () => selectRegion(i));
    const shape = region.shape ? `${region.shape[0]} 行 × ${region.shape[1]} 列` : "";
    const sourceLines = region.ocr_line_count ? `由 ${region.ocr_line_count} 行合并` : "";
    const references = regionReferences(page, region).map(([role, index]) => `${role}第 ${index + 1} 区`);
    const description = [layoutColumns[region.column], ...references, region.range || region.address,
      shape, sourceLines, region.label].filter(Boolean).join(" · ");
    const status = regionStatus(regionCases(page, region));
    counts[status]++;
    entryButton.dataset.region = i;
    entryButton.dataset.status = status;
    entryButton.title = regionLabel(region, i, status);
    entryButton.append(el("span", String(i + 1), `region-number ${regionTone(region)}`),
      el("strong", regionName(region)), el("span", description, "region-description"),
      el("span", regionStatuses[status], `region-issue-tag ${status}`));
    entry.append(entryButton);
    list.append(entry);
  }
  if (regions.length) summary.append(el("p", `${counts.ok} 区标注项通过 · ${counts.error} 区有标注错误 · ${counts.pending} 区待核对`, "subtle"));
  root.replaceChildren(summary, list);
}

function fragmentView(root, page, region) {
  if (!region) {
    root.replaceChildren(el("p", "此页没有可展示的解析区块。", "subtle"));
    return;
  }
  const location = region.range || region.address;
  const sourceLines = region.ocr_line_count ? `由 ${region.ocr_line_count} 行合并` : null;
  const details = [layoutColumns[region.column], regionName(region), location, sourceLines, regionMethods[region.method] || region.method,
    region.ocr_score == null ? null : `识别置信分 ${region.ocr_score}`].filter(Boolean);
  const reviewed = regionCases(page, region);
  const status = regionStatus(reviewed);
  const meta = el("p", `第 ${state.region + 1} 区 · ${details.join(" · ")}`, "fragment-meta");
  meta.append(el("span", regionStatuses[status], `region-issue-tag ${status}`));
  root.replaceChildren(meta);
  if (region.previousTable || region.nextTable) {
    root.append(button("查看跨页整表", "quiet", () => openContinuedTable(region)));
  }
  const references = regionReferences(page, region);
  if (references.length) {
    const panel = el("div", undefined, "fragment-links");
    for (const [role, index] of references) {
      const title = page.layout.regions[index].label;
      const label = `${role}第 ${index + 1} 区`;
      panel.append(button(title ? `${label} · ${title}` : label, "quiet", () => selectRegion(index)));
    }
    root.append(panel);
  }
  for (const issue of reviewed) {
    const note = el("div", undefined, `issue-details fragment-issue ${issue.state}`);
    describeIssue(note, issue);
    root.append(note);
  }
  if (region.omittedText !== undefined) {
    root.append(el("p", "识别为重复页眉或页脚，导出时跳过。", "subtle"), el("p", region.omittedText));
    return;
  }
  const match = region.embedded?.table || region.id;
  const marker = `<a id="${match}"></a>`;
  const start = page.raw.indexOf(marker);
  const raw = start < 0 ? "" : page.raw.slice(start + marker.length).split(/^<a id="[^"]+"><\/a>\s*$/m, 1)[0].trim();
  const content = el("div", undefined, "md-content region-markdown");
  if (!raw) {
    root.append(el("p", "这个区块没有单独写入 Markdown。", "subtle"));
    return;
  }
  const exported = document.createElement("template");
  exported.innerHTML = page.html;
  const anchor = targetBlock(exported.content, match);
  if (region.embedded) {
    const { row, col } = region.embedded;
    const cell = coveredCell(afterAnchor(anchor, "table"), row, col);
    root.append(el("p", "图片随所在单元格导出。下方是该单元格在表格里的内容。", "subtle"));
    if (cell) content.innerHTML = resolveMedia(cell.innerHTML);
    if (state.raw) content.replaceChildren(el("pre", cell?.outerHTML || raw, "raw-text"));
  } else if (state.raw) {
    content.append(el("pre", raw, "raw-text"));
  } else {
    let node = anchor?.nextElementSibling;
    while (node && !node.matches("a[id], p:has(> a[id])")) {
      content.append(node.cloneNode(true));
      node = node.nextElementSibling;
    }
    content.innerHTML = resolveMedia(content.innerHTML);
  }
  if (!state.raw) {
    for (const { target, state: status } of reviewed) {
      const cell = target.row === undefined || region.embedded ? null
        : coveredCell(content.querySelector("table"), target.row, target.col);
      const mark = cell || content.firstElementChild;
      if (mark && (status === "error" || !mark.classList.contains("error"))) {
        mark.classList.toggle("ok", status === "ok");
        mark.classList.add("target-mark", status);
      }
    }
  }
  root.append(content);
}

function annotatePageMarkdown(content, page) {
  const groups = new Map();
  const omitted = el("div", undefined, "output-region-labels");
  for (const [index, region] of page.layout.regions.entries()) {
    const status = regionStatus(regionCases(page, region));
    const column = layoutColumns[region.column];
    const chip = button(`${index + 1} ${regionName(region)}${column ? " · " + column : ""}`,
      `output-region ${regionTone(region)}`, () => selectRegion(index));
    chip.dataset.region = index;
    chip.dataset.status = status;
    chip.title = regionLabel(region, index, status);
    chip.setAttribute("aria-label", chip.title);
    if (status !== "pending") chip.append(el("span", status === "ok" ? "✓" : "!", `region-verdict ${status}`));
    const anchor = targetBlock(content, region.embedded?.table || region.id);
    if (!anchor) {
      omitted.append(chip);
      continue;
    }
    if (!groups.has(anchor)) {
      const labels = el("div", undefined, "output-region-labels");
      groups.set(anchor, labels);
      anchor.before(labels);
    }
    groups.get(anchor).append(chip);
  }
  if (omitted.childElementCount) {
    const disclosure = el("details", undefined, "output-omitted");
    disclosure.append(el("summary", `${omitted.childElementCount} 区未单独导出 · 查看区块`), omitted);
    content.append(disclosure);
  }
}

function markdownView(page) {
  const root = $("markdown-body");
  $("raw-mode").setAttribute("aria-pressed", String(state.raw));
  $("render-mode").setAttribute("aria-pressed", String(!state.raw));
  if (state.stage === "layout") {
    regionList(root, page);
    return;
  }
  if (state.stage === "fragment") {
    fragmentView(root, page, page.layout.regions[state.region]);
    return;
  }
  if (state.raw) {
    root.replaceChildren(el("pre", page.raw || "此页没有导出 Markdown 内容", "raw-text"));
    return;
  }
  const content = el("div", undefined, "md-content");
  content.innerHTML = resolveMedia(page.html);
  if (!content.textContent.trim() && !content.querySelector("img")) {
    content.append(el("p", "此页没有导出 Markdown 内容", "subtle"));
  }
  annotatePageMarkdown(content, page);
  root.replaceChildren(content);
}

function coveredCell(table, row, col) {
  if (!table) return null;
  const occupied = new Map();
  [...table.rows].forEach((tr, r) => {
    let c = 0;
    for (const td of tr.cells) {
      while (occupied.has(`${r}-${c}`)) c++;
      for (let y = r; y < r + td.rowSpan; y++) {
        for (let x = c; x < c + td.colSpan; x++) occupied.set(`${y}-${x}`, td);
      }
      c += td.colSpan;
    }
  });
  return occupied.get(`${row}-${col}`) || null;
}

function targetBlock(root, id) {
  if (!id) return null;
  const anchor = root.querySelector(`[id="${CSS.escape(id)}"]`);
  if (!anchor) return null;
  return anchor.parentElement?.tagName === "P" && !anchor.parentElement.textContent.trim()
      ? anchor.parentElement : anchor;
}

function afterAnchor(anchor, selector) {
  for (let node = anchor?.nextElementSibling; node; node = node.nextElementSibling) {
    if (node.matches("a[id], p:has(> a[id])")) return null;
    if (node.matches(selector)) return node;
  }
  return null;
}

function pinMergedCellLabels(root) {
  for (const cell of root.querySelectorAll("td[rowspan]")) {
    if (!cell.textContent.trim()) continue;
    const label = el("div", undefined, "continued-cell-label");
    label.append(...cell.childNodes);
    cell.append(label);
    cell.classList.add("continued-cell");
  }
}

function openContinuedTable(selected) {
  const item = activeItem();
  const partsById = new Map();
  for (const page of item.methods[state.method]) {
    for (const region of page.layout.regions.filter(region => region.previousTable || region.nextTable)) {
      partsById.set(region.id, { page, region });
    }
  }
  let first = selected;
  const walked = new Set([first.id]);
  while (partsById.has(first.previousTable) && !walked.has(first.previousTable)) {
    first = partsById.get(first.previousTable).region;
    walked.add(first.id);
  }
  const template = document.createElement("template");
  template.innerHTML = resolveMedia(item.final[state.method].html);
  const joined = afterAnchor(targetBlock(template.content, first.id), "table");
  if (!joined) {
    openFinalDocument();
    return;
  }
  const parts = [];
  let offset = 0;
  for (let id = first.id; partsById.has(id) && !parts.some(part => part.region.id === id);) {
    const part = partsById.get(id);
    parts.push({ ...part, firstRow: joined.rows[offset], start: offset + 1 });
    offset += part.region.shape[0];
    id = part.region.nextTable;
  }
  if (!parts.some(part => part.region.id === selected.id) || offset !== joined.rows.length) return;

  const dialog = $("continued-table");
  const scroll = $("continued-table-scroll");
  const picker = $("continued-table-page");
  const range = `${parts[0].page.label}至${parts.at(-1).page.label}`;
  $("continued-table-title").textContent = "跨页整表";
  $("continued-table-summary").textContent = `${item.title} · ${range} · ${joined.rows.length} 行`;
  for (const row of joined.rows) row.removeAttribute("data-md-line");
  const exportTable = joined.outerHTML;
  pinMergedCellLabels(joined);
  picker.replaceChildren(...parts.map(part => new Option(`${part.page.label} · 整表第 ${part.start} 行`, part.region.id)));
  picker.value = selected.id;
  picker.onchange = () => {
    const part = parts.find(({ region }) => region.id === picker.value);
    if (!part) return;
    for (const segment of parts) segment.firstRow.classList.toggle("continued-page-row", segment === part);
    const inherited = (part.region.continuedCells || []).map(cell => `「${cell.text.replaceAll("\n", "")}」（起于第 ${cell.page} 页）`);
    $("continued-table-note").textContent = inherited.length
      ? `${part.page.label}开头已续接 ${inherited.join("、")}`
      : `已定位 ${part.page.label}在整表中的第一行。`;
    scroll.scrollTo({ top: scroll.scrollTop + part.firstRow.getBoundingClientRect().top - scroll.getBoundingClientRect().top - 8, left: 0 });
  };
  $("continued-table-download").onclick = () => {
    const markdown = `# ${item.filename} · ${range}\n\n${exportTable}\n`;
    const url = URL.createObjectURL(new Blob([markdown], { type: "text/markdown;charset=utf-8" }));
    const save = el("a");
    save.href = url;
    save.download = `跨页整表-${range}.md`;
    save.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  scroll.replaceChildren(joined);
  dialog.showModal();
  picker.onchange();
}

function centerIn(pane, node, smooth) {
  if (!node) return;
  const place = node.getBoundingClientRect();
  const view = pane.getBoundingClientRect();
  pane.scrollTo({ left: pane.scrollLeft + place.left - view.left - Math.max(0, (view.width - place.width) / 2),
    top: pane.scrollTop + place.top - view.top - Math.max(0, (view.height - place.height) / 2),
    behavior: smooth ? "smooth" : "instant" });
}

function focusRegion(scroll) {
  let selected;
  for (const mark of $("source-body").querySelectorAll(".region-mark")) {
    const active = state.stage === "fragment" && Number(mark.dataset.region) === state.region;
    mark.classList.toggle("active", active);
    mark.setAttribute("aria-pressed", String(active));
    if (active) selected = mark;
  }
  if (scroll && selected) centerIn($("source-scroll"), selected, false);
}

function selectRegion(index) {
  const page = activePage();
  if (!page.layout.regions[index]) return;
  const fromPage = state.stage === "page";
  if (state.stage === "layout") state.raw = false;
  Object.assign(state, { region: index, stage: "fragment" });
  stageControls(page);
  if (fromPage) sourceView(page);
  markdownView(page);
  $("markdown-scroll").scrollTop = 0;
  focusRegion(true);
}

function selectStage(stage) {
  if (state.stage === stage) return;
  Object.assign(state, { stage, raw: false });
  if (stage === "layout") state.zoom = false;
  const page = activePage();
  stageControls(page);
  sourceView(page);
  markdownView(page);
  $("markdown-scroll").scrollTop = 0;
  requestAnimationFrame(() => {
    if (state.stage === "page") focusIssue(false);
    else focusRegion(state.stage === "fragment");
  });
}

function describeIssue(detail, issue) {
  const expected = el("span", "参考答案　" + issue.expected);
  const span = issue.actual.match(/ · \d+×\d+$/)?.[0] || "";
  const actualText = issue.target.rawText == null ? issue.actual : issue.target.rawText + span;
  const actual = el("span", "实际导出　" + actualText);
  if (issue.state === "error" && issue.type === "单元格差异" && issue.expected !== actualText) {
    const [reference, exported] = [issue.expected, actualText].map(value => [...value]);
    let first = 0, last = 0;
    while (first < reference.length && first < exported.length && reference[first] === exported[first]) first++;
    while (last < reference.length - first && last < exported.length - first &&
      reference.at(-last - 1) === exported.at(-last - 1)) last++;
    for (const [node, label, text] of [[expected, "参考答案", reference], [actual, "实际导出", exported]]) {
      const end = text.length - last;
      const difference = text.slice(first, end).join("");
      node.replaceChildren(`${label}　${text.slice(0, first).join("")}`,
        el("mark", difference.trim() ? difference : "〔此处为空〕"), text.slice(end).join(""));
    }
  }
  detail.replaceChildren(el("b", issue.title), expected, actual);
  if (issue.impact) detail.append(el("span", "影响　" + issue.impact));
}

function focusIssue(smooth) {
  if (state.stage !== "page") return;
  const group = activePage().cases[state.issue];
  const child = group?.children?.[state.cell];
  const issue = child || group;
  const root = $("markdown-body");
  for (const mark of $("source-body").querySelectorAll(".source-mark")) {
    mark.classList.toggle("active", Number(mark.dataset.issue) === state.issue);
  }
  $("source-body").querySelectorAll(".source-cell").forEach((cell) => cell.classList.remove("source-cell", "ok"));
  root.querySelectorAll(".target-mark").forEach((mark) => {
    if (mark.classList.contains("missing")) mark.remove();
    else mark.classList.remove("target-mark", "ok");
  });
  if (!issue) {
    $("issue-details").replaceChildren();
    return;
  }
  const detail = $("issue-details");
  detail.classList.toggle("ok", issue.state === "ok");
  describeIssue(detail, issue);
  let sourceNode = $("source-body").querySelector(`[data-issue="${state.issue}"]`);
  $("source-body").querySelector(".source-mark.child")?.remove();
  if (child?.source.bbox && sourceNode) {
    const mark = el("div", undefined, "source-mark active child");
    positionMark(mark, child.source);
    sourceNode.classList.remove("active");
    sourceNode.after(mark);
    sourceNode = mark;
  }
  if (issue.source.cell) {
    sourceNode = $("source-body").querySelector(`[data-cell="${CSS.escape(issue.source.cell)}"]`);
    sourceNode?.classList.add("source-cell", issue.state);
  }
  if (issue.source.label && !sourceNode) {
    sourceNode = $("source-body").querySelector(`[data-label="${CSS.escape(issue.source.label)}"]`);
  }
  centerIn($("source-scroll"), sourceNode, smooth);
  if (state.raw) {
    const raw = root.querySelector("pre");
    const lines = activePage().raw.split("\n");
    if (raw) raw.textContent = activePage().raw || "此页没有导出 Markdown 内容";
    const idLine = lines.findIndex((line) => line.includes(`id="${issue.target.anchor}"`));
    const nextAnchor = lines.findIndex((line, i) => i > idLine && line.startsWith('<a id="'));
    const rawText = issue.target.rawText || issue.actual;
    const encoded = el("span", rawText).innerHTML.replaceAll("\n", "<br>");
    const literalLine = idLine < 0 ? -1 : lines.findIndex((line, i) =>
      i > idLine && (nextAnchor < 0 || i < nextAnchor) && line.includes(encoded));
    const match = issue.target.scanReference
      ? lines.findIndex(line => line.includes(`href="${issue.target.scanReference}"`))
      : (literalLine >= 0 ? literalLine : idLine);
    if (raw && match >= 0) {
      const line = el("span", lines[match], "raw-diff");
      raw.replaceChildren(document.createTextNode(lines.slice(0, match).join("\n") + "\n"), line,
        document.createTextNode(lines.slice(match + 1).join("\n")));
      centerIn($("markdown-scroll"), line, smooth);
    } else if (raw && issue.target.missing) {
      root.prepend(el("div", "缺失 · " + issue.actual, "target-mark missing"));
      $("markdown-scroll").scrollTop = 0;
    }
    return;
  }

  const anchor = targetBlock(root, issue.target.anchor);
  let target;
  if (issue.target.missing) {
    target = el("div", "缺失 · " + issue.actual, "target-mark missing");
    if (anchor) {
      const element = afterAnchor(anchor, "table, p, h3, h4");
      (element || anchor).before(target);
    }
    else root.prepend(target);
  } else if (issue.target.row !== undefined) {
    const table = afterAnchor(anchor, "table");
    target = coveredCell(table, issue.target.row, issue.target.col) || table;
  } else if (issue.target.imageText) {
    const paragraph = afterAnchor(anchor, "p");
    target = paragraph?.querySelector("img") ? afterAnchor(paragraph, "p") || paragraph : paragraph;
  } else if (issue.target.figureImage) {
    target = afterAnchor(anchor, "p:has(img), img");
  } else if (issue.target.scanReference) {
    target = [...root.querySelectorAll("a[href]")].find(link => link.textContent.trim() === "查看原始扫描页");
  } else {
    target = afterAnchor(anchor, "table, p, h3, h4");
  }
  for (const related of issue.target.related || []) {
    afterAnchor(targetBlock(root, related), "table, p, h3, h4")?.classList.add("target-mark", issue.state);
  }
  target?.classList.add("target-mark", issue.state);
  centerIn($("markdown-scroll"), target, smooth);
}

function selectIssue(index) {
  state.issue = index;
  state.cell = null;
  issueButtons(activePage());
  if (state.stage !== "page") {
    selectStage("page");
    return;
  }
  if (state.raw) markdownView(activePage());
  focusIssue(true);
}

function refresh(redoFiles) {
  const item = activeItem();
  const page = activePage();
  if (redoFiles) files();
  metrics();
  updateHeading(item, page);
  issueButtons(page);
  stageControls(page);
  $("source-scroll").scrollTo(0, 0);
  $("markdown-scroll").scrollTo(0, 0);
  sourceView(page);
  markdownView(page);
  renderFinalDocument();
  requestAnimationFrame(() => {
    if (state.stage === "page") focusIssue(false);
    else focusRegion(state.stage === "fragment");
  });
}

const finalPanes = [$("final-render-scroll"), $("final-source-scroll")];
const finalContents = [$("final-document-content"), $("final-source-content")];
const finalPicker = $("final-document-file");
let finalPairs = [];
let finalLimits = [];
let finalTops = [0, 0];
let finalDriver = 0;
let finalHighlight;

function syncFinalScroll() {
  if (!finalPairs.length) return;
  const other = 1 - finalDriver;
  const at = finalPanes[finalDriver].scrollTop;
  let lower = 0;
  let upper = finalPairs.length - 1;
  while (lower < upper) {
    const middle = Math.ceil((lower + upper) / 2);
    if (finalPairs[middle].tops[finalDriver] <= at + .5) lower = middle;
    else upper = middle - 1;
  }
  const current = finalPairs[lower];
  const next = finalPairs[lower + 1]?.tops ?? finalLimits;
  const distance = next[finalDriver] - current.tops[finalDriver];
  const fraction = distance > 0 ? Math.max(0, Math.min(1, (at - current.tops[finalDriver]) / distance)) : 0;
  finalPanes[other].scrollTop = at === 0 ? 0 : current.tops[other] + fraction * (next[other] - current.tops[other]);
  finalTops = finalPanes.map(pane => pane.scrollTop);
  if (current !== finalHighlight) {
    finalHighlight?.highlight.forEach(node => node.classList.remove("final-sync-current"));
    current.highlight.forEach(node => node.classList.add("final-sync-current"));
    finalHighlight = current;
  }
}

function measureFinalScroll() {
  if (!finalPairs.length) return;
  const frames = finalPanes.map(pane => {
    const inset = parseFloat(getComputedStyle(pane).paddingTop);
    const origin = pane.getBoundingClientRect().top + pane.clientTop + inset - pane.scrollTop;
    return { origin, inset, focusOffset: Math.round(pane.clientHeight * .26) };
  });
  for (const pair of finalPairs) {
    pair.tops = pair.nodes.map((node, index) => {
      const { origin, focusOffset } = frames[index];
      const top = Math.max(0, node.getBoundingClientRect().top - origin);
      // Ease into the reading position so the first lines stay visible at the start.
      return top - Math.min(focusOffset, top / 2);
    });
  }
  // Leave enough space to align the last passage at the same reading position.
  const tails = finalPanes.map((pane, index) => {
    const { origin, inset } = frames[index];
    const contentHeight = finalContents[index].getBoundingClientRect().bottom - origin + 2 * inset;
    return Math.max(0, Math.ceil(finalPairs.at(-1).tops[index] + pane.clientHeight - contentHeight));
  });
  finalPanes.forEach((pane, index) => pane.style.setProperty("--final-tail", `${tails[index]}px`));
  finalLimits = finalPanes.map(pane => pane.scrollHeight - pane.clientHeight);
  syncFinalScroll();
}

const finalResize = new ResizeObserver(measureFinalScroll);
for (const node of [...finalPanes, ...finalContents]) finalResize.observe(node);

function renderFinalDocument() {
  const item = data.items.find(file => file.id === finalPicker.value);
  const final = item?.final?.[state.method];
  $("final-document").hidden = !final;
  if (!final) return;
  const [rendered, source] = finalContents;
  const key = `${item.id}-${state.method}`;
  if (rendered.dataset.view === key) return;
  $("final-document-meta").textContent = $("method").selectedOptions[0].textContent;
  const download = $("final-document-download");
  download.href = assetUrl(final.markdown);
  download.download = item.filename.replace(/\.[^.]+$/, "") + "-最终.md";
  rendered.innerHTML = resolveMedia(final.html);
  pinMergedCellLabels(rendered);
  const ids = new Set();
  for (const anchor of rendered.querySelectorAll("[id]")) {
    ids.add(anchor.id);
    anchor.id = `final-${anchor.id}`;
  }
  for (const anchor of rendered.querySelectorAll('a[href^="#"]')) {
    const original = anchor.getAttribute("href").slice(1);
    if (ids.has(original)) anchor.setAttribute("href", `#final-${original}`);
  }

  const sourceFragment = document.createDocumentFragment();
  const lines = (final.raw.match(/[^\n]*\n|[^\n]+$/g) || []).map((line, index) => {
    const node = el("span", line, "final-code-line");
    node.dataset.line = index + 1;
    sourceFragment.append(node);
    return node;
  });
  source.style.setProperty("--final-line-gutter", `${String(lines.length).length + .5}ch`);
  source.replaceChildren(sourceFragment);
  finalPairs = [];
  for (const anchor of rendered.querySelectorAll("[data-md-line]")) {
    const row = anchor.matches("tr");
    const target = row ? anchor : anchor.nextElementSibling;
    const start = Number(anchor.dataset.mdLine) - 1;
    const line = lines[start];
    if (!target || !line) continue;
    let end = start;
    if (row) {
      while (end + 1 < lines.length && lines[end].textContent.trim() !== "</tr>") end++;
    }
    const nodes = [target, line];
    finalPairs.push({ nodes, highlight: end > start ? [target, ...lines.slice(start, end + 1)] : nodes });
  }
  rendered.dataset.view = key;
  finalHighlight = null;
  finalDriver = 0;
  finalPanes.forEach(pane => { pane.scrollTop = 0; pane.scrollLeft = 0; });
  measureFinalScroll();
}

function openFinalDocument() {
  finalPicker.value = state.item;
  renderFinalDocument();
  $("final-document").scrollIntoView({ block: "start" });
}

function showSection(index) {
  const page = activeItem().methods[state.method][index];
  if (!page) return;
  if (state.stage === "fragment") state.stage = "layout";
  Object.assign(state, { section: index, issue: 0, cell: null, region: 0,
    zoom: state.stage !== "layout" && state.item === "catalog" && Boolean(pageErrors(page)) });
  refresh(false);
}

function renderRevisionCases() {
  const labels = {
    "Model · 第 2 列": "型号 SW25100 读错",
    "Model · 第 3 列": "型号 SW25200 读错",
    "Internal Resistance": "内阻的不等号和单位读错",
    "Charge Voltage": "充电电压的 ± 读错",
    "Charge Mode": "充电说明漏了逗号",
    "Charge Cut-off Voltage": "截止电压的 ± 读成 +",
    "Pressure bench": "有框表的文字散开了",
    "Vibration bench": "无框表漏掉了",
    "整页扫描被导出为插图": "整页扫描被当成插图",
  };
  const descriptions = {
    "Charge Mode": "第二个 29.2V 后应有逗号，改后仍缺。",
    "Pressure bench": "13 格原来散在正文，改后回到表格。",
    "Vibration bench": "13 格原来没有排成表，改后回到表格。",
    "整页扫描被导出为插图": "改前插入整页图，改后只保留原页链接。",
  };
  let total = 0;
  let fixed = 0;
  const remaining = data.items.reduce((total, item) => total + differenceCount(item, true, "optimized"), 0);
  for (const item of data.items) {
    item.methods.hybrid.forEach((page, section) => {
      const cases = page.cases.map((before, issue) => ({ before, issue }))
        .filter(({ before }) => before.state === "error" && before.impact);
      if (!cases.length) return;

      const group = el("section", undefined, "case-group");
      const list = el("ul");
      const name = item.id === "catalog" ? "画册电池参数表" : "压力台扫描件";
      group.append(el("h3", `${name} · ${page.label} · ${cases.length} 组`), list);
      for (const { before, issue } of cases) {
        const updated = item.methods.optimized[section].cases;
        const next = updated.findIndex(candidate => candidate.title === before.title);
        const after = updated[next];
        const isFixed = after?.state === "ok";
        total++;
        fixed += Number(isFixed);

        const title = labels[before.title] || before.title;
        const detail = descriptions[before.title] || `${before.target.rawText || before.actual} → ${after?.target.rawText || before.expected}`;
        const row = el("li", undefined, "case-row");
        const description = el("div");
        const heading = el("div", undefined, "case-name");
        const status = isFixed ? "已修好" : (after ? "未修好" : "待复查");
        heading.append(el("strong", title), el("span", status, isFixed ? "case-status fixed" : "case-status pending"));
        description.append(heading, el("p", detail));

        const actions = el("div", undefined, "case-actions");
        for (const [method, label, target] of [["hybrid", "看改前", issue], ["optimized", "看改后", next]]) {
          if (target < 0) continue;
          const action = button(label, method === "optimized" ? "quiet case-after" : "quiet", () => {
            Object.assign(state, { item: item.id, method, section, issue: target, cell: null, region: 0, stage: "page",
              zoom: item.id === "catalog", raw: false });
            $("method").value = method;
            refresh(true);
            $("workspace").focus({ preventScroll: true });
            $("workspace").scrollIntoView({ block: "start" });
          });
          action.setAttribute("aria-label", `${title}，${label}`);
          actions.append(action);
        }
        row.append(description, actions);
        list.append(row);
      }
      $("featured-cases").append(group);
    });
  }

  $("examples-heading").textContent = `改前 ${total} 组错误 → 改后剩 ${remaining} 组`;
  $("examples-summary").textContent = `同一批旧样本的标注范围内，${fixed} 组已修好。点任意一组的「看改前」或「看改后」，直接定位原文件和 Markdown。`;
  $("examples").hidden = false;
  $("back-to-cases").hidden = false;
}

function renderRevisionReport() {
  renderRevisionCases();
  $("layout-example").hidden = false;
  for (const [id, method] of [["layout-before", "hybrid"], ["layout-after", "optimized"]]) {
    $(id).addEventListener("click", () => {
      const selected = $("layout-example-choice").selectedOptions[0];
      const item = data.items.find(row => row.id === selected.dataset.item);
      const pageLabel = `第 ${selected.dataset.page} 页`;
      const section = item.methods[method].findIndex(page => page.label === pageLabel);
      Object.assign(state, { item: item.id, method, section, issue: 0, cell: null, region: 0, stage: "layout", raw: false, zoom: false });
      $("method").value = method;
      refresh(true);
      $("workflow-stages").scrollIntoView({ block: "start" });
    });
  }

  const before = data.metrics.hybrid.groups;
  const after = data.metrics.optimized.groups;
  const fraction = (result) => `${result.matched}/${result.expected}`;
  const rows = [
    ["扫描页 · 正文 F1", percent(before.scan.body.f1), percent(after.scan.body.f1),
      `都是 ${after.scan.body.matched} 个正文字符对上。多出的字符从 ${before.scan.body.predicted - before.scan.body.matched} 降到 ${after.scan.body.predicted - after.scan.body.matched}。`],
    ["扫描页 · 表格 F1", percent(before.scan.table.f1), percent(after.scan.table.f1),
      `正确单元格从 ${fraction(before.scan.table)} 到 ${fraction(after.scan.table)}。画册剩一处逗号漏读。`],
    ["扫描页 · 找到了几张表", fraction(before.scan.table_regions), fraction(after.scan.table_regions),
      "压力台的有框表和无框表都找了回来。"],
    ["扫描页 · 多导出的插图", `${before.scan.image.predicted - before.scan.image.matched} 张`,
      `${after.scan.image.predicted - after.scan.image.matched} 张`, "整页扫描图改成原页链接。"],
    ["5 个旧案例 · 整体得分", percent(before.all.macro), percent(after.all.macro),
      "本次提升来自扫描页。有文字层的 PDF 和 Excel 的验收分数一致。"],
  ];
  $("revision-score-rows").replaceChildren(...rows.map(([label, previous, current, reason]) => {
    const row = el("tr");
    const heading = el("th", label);
    heading.scope = "row";
    row.append(heading, el("td", previous, "score-number"), el("td", current, "score-number score-after"), el("td", reason));
    return row;
  }));
  $("changes").hidden = false;
  $("final-merge-link").hidden = false;
}

$("metric-download").href = assetUrl("metrics.json");
if (data.reviewScope) {
  $("scope").options[0].textContent = `全部 ${data.items.length} 个旧案例`;
  $("scope").options[$("scope").options.length - 1].textContent = "当前案例";
  $("coverage").hidden = false;
}
const packageName = data.package;
if (packageName) {
  const pack = $("benchmark-pack");
  pack.href = assetUrl(packageName);
  pack.download = packageName;
  pack.hidden = false;
}
const methodLabels = { optimized: "改后 · 用 Tesseract 认字", hybrid: "改前 · 用 Tesseract 认字", native: "改前 · 关闭图片认字" };
$("method").replaceChildren(...Object.entries(data.metrics).map(([key, method]) =>
  new Option((revisionAvailable && methodLabels[key]) || method.label, key)));
$("method").addEventListener("change", (event) => {
  Object.assign(state, { method: event.target.value, issue: 0, cell: null, region: 0 });
  if (state.stage === "fragment") state.stage = "layout";
  refresh(true);
});
$("scope").addEventListener("change", (event) => { state.scope = event.target.value; metrics(); });
$("section").addEventListener("change", (event) => showSection(Number(event.target.value)));
$("previous-page").addEventListener("click", () => showSection(state.section - 1));
$("next-page").addEventListener("click", () => showSection(state.section + 1));
$("open-layout").addEventListener("click", () => selectStage("layout"));
for (const control of document.querySelectorAll("[data-stage]")) {
  control.addEventListener("click", () => selectStage(control.dataset.stage));
}
$("region-select").addEventListener("change", event => selectRegion(Number(event.target.value)));
$("previous-region").addEventListener("click", () => selectRegion(state.region - 1));
$("next-region").addEventListener("click", () => selectRegion(state.region + 1));
$("markdown-body").addEventListener("click", (event) => {
  const anchor = event.target.closest('a[href^="#"]');
  const id = anchor?.getAttribute("href").slice(1) || "";
  const pageNumber = /^p(\d+)-/.exec(id)?.[1];
  if (!pageNumber) return;
  const index = activeItem().methods[state.method].findIndex(page => page.label === `第 ${pageNumber} 页`);
  if (index < 0 || index === state.section) return;
  event.preventDefault();
  state.stage = "page";
  showSection(index);
  requestAnimationFrame(() => centerIn($("markdown-scroll"), targetBlock($("markdown-body"), id), false));
});
$("zoom").addEventListener("click", () => {
  state.zoom = !state.zoom;
  sourceView(activePage());
  requestAnimationFrame(() => {
    if (state.stage === "page") focusIssue(false);
    else focusRegion(state.stage === "fragment");
  });
});
$("raw-mode").addEventListener("click", () => { state.raw = true; markdownView(activePage()); focusIssue(false); });
$("render-mode").addEventListener("click", () => { state.raw = false; markdownView(activePage()); focusIssue(false); });
finalPicker.replaceChildren(...data.items.map(item => new Option(
  item.id === "sap" ? "SAP 系统物料编码及描述规则" : item.title, item.id)));
finalPicker.value = data.items.some(item => item.id === "sap") ? "sap" : data.default;
finalPicker.addEventListener("change", renderFinalDocument);
finalPanes.forEach((pane, index) => pane.addEventListener("scroll", () => {
  // Ignore events triggered by moving the other pane or scrolling horizontally.
  if (pane.scrollTop === finalTops[index]) return;
  finalDriver = index;
  syncFinalScroll();
}, { passive: true }));
if (revisionAvailable) renderRevisionReport();
renderTiming();
refresh(true);
