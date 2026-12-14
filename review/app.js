"use strict";

const data = window.REVIEW_DATA;
const $ = (name) => document.getElementById(name);
const families = { native: "文字版 PDF", scan: "扫描 PDF", xlsx: "Excel" };
const revisionAvailable = Boolean(data.reviewScope && data.metrics.hybrid && data.metrics.optimized);
const state = { item: data.default, method: Object.keys(data.metrics)[0], scope: "all", section: 0, issue: 0, cell: null,
  raw: false, zoom: data.default === "catalog" };
const activeItem = () => data.items.find((item) => item.id === state.item);
const activePage = () => activeItem().methods[state.method][state.section];
const percent = (value) => value == null ? "—" : (100 * value).toFixed(1) + "%";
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
        Object.assign(state, { item: row.id, section: 0, issue: 0, cell: null, zoom: false });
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
  $("workspace").querySelector(".review").classList.toggle("has-page-error", Boolean(pageErrors(page)));
  const buttons = [];
  if (item.download) buttons.push(link("源文件", item.download));
  buttons.push(link(item.family === "xlsx" ? "本表 Markdown" : "本页 Markdown", page.markdown));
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
    return;
  }
  $("zoom").hidden = false;
  $("zoom").textContent = state.zoom ? "适应宽度" : "放大源页";
  const canvas = el("div", undefined, "page-canvas" + (state.zoom ? " zoomed" : ""));
  const img = el("img");
  img.src = assetUrl(page.source);
  img.alt = page.label + "源文件";
  img.addEventListener("load", () => focusIssue(false), { once: true });
  canvas.append(img);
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

function markdownView(page) {
  const root = $("markdown-body");
  $("raw-mode").setAttribute("aria-pressed", String(state.raw));
  $("render-mode").setAttribute("aria-pressed", String(!state.raw));
  if (state.raw) {
    root.replaceChildren(el("pre", page.raw || "此页没有导出 Markdown 内容", "raw-text"));
    return;
  }
  const content = el("div", undefined, "md-content");
  content.innerHTML = resolveMedia(page.html);
  root.replaceChildren(content);
  if (!content.textContent.trim() && !content.querySelector("img")) {
    content.append(el("p", "此页没有导出 Markdown 内容", "subtle"));
  }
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
  return anchor.parentElement.tagName === "P" && !anchor.parentElement.textContent.trim()
      ? anchor.parentElement : anchor;
}

function afterAnchor(anchor, selector) {
  for (let node = anchor?.nextElementSibling; node; node = node.nextElementSibling) {
    if (node.matches("a[id], p:has(> a[id])")) return null;
    if (node.matches(selector)) return node;
  }
  return null;
}

function centerIn(pane, node, smooth) {
  if (!node) return;
  const place = node.getBoundingClientRect();
  const view = pane.getBoundingClientRect();
  pane.scrollTo({ left: pane.scrollLeft + place.left - view.left - Math.max(0, (view.width - place.width) / 2),
    top: pane.scrollTop + place.top - view.top - Math.max(0, (view.height - place.height) / 2),
    behavior: smooth ? "smooth" : "instant" });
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
  $("source-scroll").scrollTo(0, 0);
  $("markdown-scroll").scrollTo(0, 0);
  sourceView(page);
  markdownView(page);
  requestAnimationFrame(() => focusIssue(false));
}

function showSection(index) {
  const page = activeItem().methods[state.method][index];
  if (!page) return;
  Object.assign(state, { section: index, issue: 0, cell: null, zoom: state.item === "catalog" && Boolean(pageErrors(page)) });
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
            Object.assign(state, { item: item.id, method, section, issue: target, cell: null, zoom: item.id === "catalog", raw: false });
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
  Object.assign(state, { method: event.target.value, issue: 0, cell: null });
  refresh(true);
});
$("scope").addEventListener("change", (event) => { state.scope = event.target.value; metrics(); });
$("section").addEventListener("change", (event) => showSection(Number(event.target.value)));
$("previous-page").addEventListener("click", () => showSection(state.section - 1));
$("next-page").addEventListener("click", () => showSection(state.section + 1));
$("markdown-body").addEventListener("click", (event) => {
  const anchor = event.target.closest('a[href^="#"]');
  const id = anchor?.getAttribute("href").slice(1) || "";
  const pageNumber = /^p(\d+)-/.exec(id)?.[1];
  if (!pageNumber) return;
  const index = activeItem().methods[state.method].findIndex(page => page.label === `第 ${pageNumber} 页`);
  if (index < 0 || index === state.section) return;
  event.preventDefault();
  showSection(index);
  requestAnimationFrame(() => centerIn($("markdown-scroll"), targetBlock($("markdown-body"), id), false));
});
$("zoom").addEventListener("click", () => {
  state.zoom = !state.zoom;
  sourceView(activePage());
  requestAnimationFrame(() => focusIssue(false));
});
$("raw-mode").addEventListener("click", () => { state.raw = true; markdownView(activePage()); focusIssue(false); });
$("render-mode").addEventListener("click", () => { state.raw = false; markdownView(activePage()); focusIssue(false); });
if (revisionAvailable) renderRevisionReport();
state.section = Math.max(0, activeItem().methods[state.method].findIndex(page => pageErrors(page)));
refresh(true);
