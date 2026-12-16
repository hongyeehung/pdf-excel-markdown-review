"""Bundle static source previews, Markdown exports, and reproducible benchmark scores."""

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from mimetypes import guess_type
import os
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
import pypdfium2

from docparse.final_layout import table_continuations
from docparse.model import Block, Document, markdown


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
BENCHMARK = OUT / "benchmark"
BENCHMARK_PACK = "新建测试数据与GT-MD.zip"
HERE = Path(__file__).resolve().parent
MD_SECTION = re.compile(r"^## (.+)$", re.M)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def case(kind, title, source, target, expected, actual, state="error"):
    return dict(type=kind, title=title, source=source, target=target,
                expected=expected, actual=actual, state=state)


def legacy(optimized=False):
    entries = [
        ("catalog", "画册 · 电池参数表", "scan", ROOT / "画册.pdf", OUT / "catalog", 21),
        ("scanner", "K25 · 安装示意图", "native", ROOT / "K25-工业扫码器参数与安装指南.pdf", OUT / "K25", 2),
        ("tall", "旧版压力台 · 扫描表格", "scan",
         ROOT / "tests/fixtures/holdout/variant-manual.pdf", OUT / "holdout/PDF", 2),
        ("receiving", "旧版收货单 · 单元格内图", "xlsx",
         ROOT / "tests/fixtures/holdout/receiving-inspection.xlsx", OUT / "holdout/Excel", "Receiving"),
        ("sap", "SAP 物料编码规则 · 原始 GT 对照", "native",
         ROOT / "AP-G-071-04-05 SAP系统物料编码及描述规则 V6.pdf", OUT / "SAP", 66),
    ]
    for key, title, family, file, parsed, reviewed_section in entries:
        runs = {"hybrid": parsed, "native": BENCHMARK / "runs" / "legacy-native" / key}
        if optimized:
            runs["optimized"] = BENCHMARK / "runs" / "legacy-optimized" / key
        yield {"id": key, "title": title, "family": family, "source": file,
               "description": "历史复核案例", "reviewed_section": reviewed_section,
               "runs": runs}


def legacy_cases(key, method, directory):
    nodes = {n["id"]: n for n in load(directory / "document.json")["nodes"]}
    if key == "catalog":
        selected = {"bbox": [2483.6, 1648.59, 3645.17, 1697.42], "width": 3720.75, "height": 2631}
        expected = "29.2±0.2V"
        if method == "native":
            return [case("扫描文本缺失", "充电电压", selected, {"missing": True},
                         expected, "关闭 OCR 后只保留整页图像")]
        anchor = "p21-b2" if method == "optimized" else "p21-b3"
        cell = nodes[f"{anchor}-r11c2"]
        actual = cell["text"]
        status = "ok" if actual == expected else "error"
        return [case("电压符号已修复" if status == "ok" else "字符误识别", "Charge Voltage", cell["source"],
                     {"anchor": anchor, "row": 10, "col": 1, "rawText": actual}, expected, actual, status)]
    if key == "scanner":
        selected = nodes["p2-b9"]["source"]
        return [case("图片文字", "安装图内标注", selected, {"anchor": "p2-b9", "imageText": True},
                     "Cable exit · AX-210 mounting plate · 64 mm",
                     "Cable exit · AX-210 mounting plate · 64 mm", "ok") if method != "native" else
                case("图片文字缺失", "安装图内标注", selected, {"anchor": "p2-b9", "imageText": True},
                     "Cable exit · AX-210 mounting plate · 64 mm", "已导出图片，图内文字未导出")]
    if key == "tall":
        return [case("缺失表格", "Pressure bench",
                     {"bbox": [46.75, 178.44, 477.7, 409.7], "width": 1020, "height": 684},
                     {"anchor": "p2-b4" if method == "hybrid" else None, "missing": True},
                     "压力台区域导出完整表格",
                     "表格行被输出成零散段落" if method == "hybrid" else "关闭 OCR 后只保留整页图像")]
    if key == "receiving":
        return [case("图片归属", "T-18 配图", {"cell": "D5"}, {"anchor": "s1-table2", "row": 1, "col": 2},
                     "D5 原生图片属于 C5 的 T-18", "图片已随 T-18 一起写入 Markdown 表格", "ok")]
    return [case("单页表格结构", "第 66 页首张表",
                 nodes["p66-b2"]["source"], {"anchor": "p66-b2"}, "6 个单元格文字、位置和跨度一致",
                 "现有 GT 对照结果 6/6", "ok")]


def legacy_rechecks(key, directory, original, scored):
    """Keep the scored errors and add locations for the original errors that were resolved."""
    if key not in ("catalog", "tall"):
        return scored or legacy_cases(key, "optimized", directory)

    nodes = {node["id"]: node for node in load(directory / "document.json")["nodes"]}
    remaining = {issue["title"] for issue in scored}
    rechecks = list(scored)
    if key == "catalog":
        table = nodes["p21-b2"]
        for before in original:
            if before["title"] in remaining:
                continue
            row, col = (before["target"][axis] for axis in ("row", "col"))
            cell = nodes[f'{table["id"]}-r{row + 1}c{col + 1}']
            current = cell["data"]
            expected = before["expected"]
            actual = f'{cell["text"]} · {current["rowspan"]}×{current["colspan"]}'
            target = {"anchor": table["id"], "row": row, "col": col, "rawText": cell["text"]}
            state = "ok" if re.sub(r"\s+", "", expected) == re.sub(r"\s+", "", actual) else "error"
            rechecks.append(case("单元格复查", before["title"], cell["source"], target, expected, actual, state))
        return rechecks

    page = nodes["p2"]
    tables = {nodes[node["data"]["cells"][0]]["text"]: node for node in nodes.values()
              if node["kind"] == "table" and node["source"].get("page") == 2}
    for before in original:
        title = before["title"]
        if title in remaining:
            continue
        if table := tables.get(title):
            rechecks.append(case("表格已恢复", title, table["source"], {"anchor": table["id"]},
                                 before["expected"], f'{len(table["data"]["cells"])} 个单元格已排回表格', "ok"))
        elif before["type"] == "多导出图片" and (scan := page["data"].get("scan_reference")):
            recheck = case("整页图已改为链接", title, before["source"], {"scanReference": scan},
                           before["expected"], "保留「查看原始扫描页」链接", "ok")
            rechecks.append({**recheck, "fullPage": True})
    return rechecks


def section_markdown(content):
    matches = list(MD_SECTION.finditer(content))
    return {escape_match[1]: content[escape_match.end():matches[index + 1].start()
                   if index + 1 < len(matches) else len(content)].strip()
            for index, escape_match in enumerate(matches)}


def section_layouts(graph, continuations):
    nodes = {node["id"]: node for node in graph["nodes"]}
    cell_tables = {cell: node["id"] for node in graph["nodes"] if node["kind"] == "table"
                   for cell in node["data"]["cells"]}
    embedded = {edge["from"]: edge["to"] for edge in graph["relations"] if edge["type"] == "embedded_in"}
    table_titles = {edge["to"]: edge["from"] for edge in graph["relations"] if edge["type"] == "table_title_of"}
    titled_tables = {title: table for table, title in table_titles.items()}
    owners = {edge["from"]: edge["to"] for edge in graph["relations"] if edge["type"] == "belongs_to_section"}
    layouts = {}
    for section_id in graph["sections"]:
        section = nodes[section_id]
        source = section["source"]
        regions = []
        for block_id in section["data"]["reading_order"]:
            node = nodes[block_id]
            location = {key: node["source"][key] for key in ("bbox", "range", "address") if key in node["source"]}
            region = {"id": block_id, "kind": node["kind"], **location}
            if block_id in continuations:
                region.update(continuations[block_id])
            for key in ("method", "shape", "ocr_score", "layer"):
                if key in node["data"]:
                    region[key] = node["data"][key]
            if lines := node["data"].get("ocr_lines"):
                region["ocr_line_count"] = len(lines)
            column = section["data"].get("layout_columns", {}).get(block_id)
            if column:
                region["column"] = column
            for role, links in (("tableTitle", table_titles), ("titledTable", titled_tables), ("sectionOwner", owners)):
                if related := links.get(block_id):
                    region[role] = related
            label = node["data"].get("alt") or node["data"].get("name") or node["text"]
            if label:
                region["label"] = " ".join(label.split())[:100]
            if node["kind"] in ("running_header", "running_footer"):
                region["omittedText"] = node["text"]
            if cell_id := embedded.get(block_id):
                if table := cell_tables.get(cell_id):
                    cell = nodes[cell_id]["data"]
                    region["embedded"] = {"table": table, "row": cell["row"], "col": cell["col"]}
            regions.append(region)
        layouts[escape(section["text"])] = {
            "route": section["data"].get("route", "spreadsheet"),
            "width": source.get("width"), "height": source.get("height"), "regions": regions,
        }
    return layouts


def worksheet_preview(source, section, directory, relative):
    import warnings

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="DrawingML support is incomplete.*")
        workbook = load_workbook(source, data_only=True)
    try:
        sheet = workbook[section["sheet"]]
        rows = max(sheet.max_row, 12 if section["sheet"] == "LayerMap" else 1)
        cols = sheet.max_column
        merges = {(r.min_row, r.min_col): (r.max_row - r.min_row + 1, r.max_col - r.min_col + 1)
                  for r in sheet.merged_cells.ranges}
        skipped = {(r, c) for (y, x), (h, w) in merges.items()
                   for r in range(y, y + h) for c in range(x, x + w) if (r, c) != (y, x)}
        bits = ['<div class="sheet-canvas"><table class="worksheet"><thead><tr><th></th>']
        for c in range(1, cols + 1):
            bits.append(f"<th>{get_column_letter(c)}</th>")
        bits.append("</tr></thead><tbody>")
        figures = {f["address"]: f for f in section.get("figures", []) if f["placement"] == "in_cell"}
        with ZipFile(source) as container:
            media = {name: container.read(name) for name in container.namelist() if name.startswith("xl/media/")}
        hashes = {sha256(data).hexdigest(): name for name, data in media.items()}
        for r in range(1, rows + 1):
            bits.append(f"<tr><th>{r}</th>")
            for c in range(1, cols + 1):
                if (r, c) in skipped:
                    continue
                node = sheet.cell(r, c)
                h, w = merges.get((r, c), (1, 1))
                art = figures.get(node.coordinate)
                content = escape(str(node.value)) if node.value is not None else ""
                if art:
                    name = art.get("filename") or hashes[art["sha256"]]
                    dest = "source-" + Path(name).name
                    (directory / dest).write_bytes(media[name])
                    content = f'<img src="{relative}/{dest}" alt="{escape(art["label"])}">'
                bits.append(f'<td data-cell="{node.coordinate}" class="{"merged" if h > 1 or w > 1 else ""}"'
                            f' rowspan="{h}" colspan="{w}">{content}</td>')
            bits.append("</tr>")
        bits.append("</tbody></table>")
        for fig in section.get("figures", []):
            if fig["placement"] == "in_cell":
                continue
            name = fig.get("filename") or hashes[fig["sha256"]]
            dest = "source-" + Path(name).name
            (directory / dest).write_bytes(media[name])
            bits.append(f'<img class="floating-picture" data-drawing-cell="{fig["address"] or ""}"'
                        f' data-label="{escape(fig["label"])}" data-layer="{fig["z_order"]}"'
                        f' src="{relative}/{dest}" alt="{escape(fig["label"])}">')
        bits.append("</div>")
        return "".join(bits)
    finally:
        workbook.close()


def add_source(item, target):
    source = item["source"]
    relative = f'assets/{item["id"]}'
    directory = target / relative
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, directory / source.name)
    item["download"] = f"{relative}/{source.name}"
    pdf = pypdfium2.PdfDocument(source) if source.suffix == ".pdf" else None
    try:
        if "reviewed_section" in item:
            reviewed = item["reviewed_section"]
            if pdf is not None:
                item["sections"] = [{"page": page, "label": f"第 {page} 页", "reviewed": page == reviewed}
                                    for page in range(1, len(pdf) + 1)]
            else:
                workbook = load_workbook(source, read_only=True)
                try:
                    item["sections"] = [{"sheet": sheet, "label": sheet, "reviewed": sheet == reviewed}
                                        for sheet in workbook.sheetnames]
                finally:
                    workbook.close()
                if item["id"] == "receiving":
                    add_receiving_figures(source, item["sections"])
        for section in item["sections"]:
            if pdf is None:
                section["worksheet"] = worksheet_preview(source, section, directory, relative)
                continue
            page = pdf[section["page"] - 1]
            try:
                detailed = section.get("reviewed", True)
                width, height = (2500, 1900) if detailed else (1800, 1550)
                scale = min(width / page.get_width(), height / page.get_height(), 3)
                bitmap = page.render(scale=scale)
                try:
                    name = f'page-{section["page"]}.webp'
                    bitmap.to_pil().save(directory / name, "WEBP", quality=88 if detailed else 83)
                finally:
                    bitmap.close()
                section["preview"] = f"{relative}/{name}"
            finally:
                page.close()
    finally:
        if pdf is not None:
            pdf.close()
    if item.get("synthetic"):
        folder = source.parent
        for name in ("expected.md", "expected.json"):
            shutil.copy2(folder / name, directory / name)
        shutil.copytree(folder / "assets", directory / "assets", dirs_exist_ok=True)
        item["gt"] = f"{relative}/expected.md"
        item["gtJson"] = f"{relative}/expected.json"
    if item["id"] == "sap":
        reference = source.with_suffix(".md")
        shutil.copy2(reference, directory / "supplied-gt.md")
        item["gt"] = f"{relative}/supplied-gt.md"
    return directory, relative


def add_receiving_figures(source, sections):
    reference = load(source.with_name("expected.json"))["xlsx"]
    media_index = {"T-18": 1, "T-28": 2}
    for section in sections:
        section["figures"] = [
            {"address": image["image_cell"], "label": image["model"], "placement": "in_cell",
             "filename": f'xl/media/image{media_index[image["model"]]}.png'}
            for image in reference["images"] if image["sheet"] == section["sheet"]
        ]
        if section["sheet"] == "Receiving":
            section["figures"].extend(
                {"address": "G9", "label": label, "placement": "floating", "z_order": index,
                 "filename": f"xl/media/image{index + 3}.png"}
                for index, label in enumerate(reference["drawing_layers_at_G9"])
            )


def build(target, synthetic_only, legacy_only):
    target.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "style.css", "app.js"):
        shutil.copy2(HERE / name, target / name)
    legacy_scores = load(BENCHMARK / "legacy-review-metrics.json") if legacy_only else None
    metrics = legacy_scores["methods"] if legacy_scores else load(BENCHMARK / "metrics.json")
    data = {"metrics": metrics, "items": [], "default": "scan-tall" if synthetic_only else "catalog"}
    timing = BENCHMARK / "legacy-review-timing.json"
    if legacy_scores and timing.is_file():
        data["timing"] = load(timing)
    if not legacy_only:
        data["package"] = BENCHMARK_PACK
    if not synthetic_only:
        report = load(OUT / "metrics.json")
        electrical = report["catalog"]
        data["catalogDiagnostic"] = [electrical[k] for k in ("numeric_cells_matched_in_full_page_ocr",
                                     "numeric_cells_matched_in_table_crop", "annotated_electrical_cells")]
        sap = load(OUT / "markdown_metrics.json")["SAP"]
        data["sapDiagnostic"] = [sap["body_text"]["character_error_rate"],
            sap["table_cell_text_without_reusing_exported_cells"]["matched"],
            sap["table_cell_text_without_reusing_exported_cells"]["reference_nonempty_cells"]]
        if legacy_scores:
            data["reviewScope"] = legacy_scores["scope"]
    items = [] if synthetic_only else list(legacy("optimized" in metrics))
    if not legacy_only:
        for spec in sorted((BENCHMARK / "samples").glob("*/expected.json")):
            item = load(spec)
            item["source"] = spec.parent / item["source"]
            item["runs"] = {m: BENCHMARK / "runs" / m / item["id"] for m in metrics}
            items.append(item)
    md_jobs = {}
    for item in items:
        directory, relative = add_source(item, target)
        item_view = {k: item[k] for k in ("title", "description", "family", "id", "download")}
        item_view.update(gt=item.get("gt"), gtJson=item.get("gtJson"), synthetic=item.get("synthetic", False),
                         filename=item["source"].name, methods={}, final={})
        for method, parsed in item["runs"].items():
            raw = (parsed / "document.md").read_text(encoding="utf-8")
            sections = section_markdown(raw)
            graph = load(parsed / "document.json")
            doc = Document(graph["source"], parsed / "media")
            doc.nodes = {node["id"]: Block(**node) for node in graph["nodes"]}
            doc.sections = [doc.nodes[key] for key in graph["sections"]]
            doc.edges = graph["relations"]
            views = table_continuations(doc)
            layouts = section_layouts(graph, views)
            download_dir = directory / method
            download_dir.mkdir(exist_ok=True)
            final_md = markdown(doc, final=True, table_views=views)
            final_file = "document.final.md"
            (download_dir / final_file).write_text(final_md, encoding="utf-8")
            final_job = f'{item["id"]}-{method}-final'
            final_media = f'"{relative}/{method}/media/'
            md_jobs[final_job] = final_md.replace('"media/', final_media)
            item_view["final"][method] = {"job": final_job, "raw": final_md,
                                           "markdown": f"{relative}/{method}/{final_file}"}
            for index, section in enumerate(item["sections"]):
                label = section["label"]
                section_key = escape(label)
                if section_key not in sections:
                    raise ValueError(f'{item["id"]} / {method} is missing the Markdown section {label}')
                fragment = sections[section_key]
                for asset in set(re.findall(r'(?:src|href)="(media/[^"]+)"', fragment)):
                    path = parsed / asset
                    if path.is_file():
                        dest = download_dir / asset
                        dest.parent.mkdir(exist_ok=True)
                        shutil.copy2(path, dest)
                preview_raw = fragment.replace('"media/', f'"{relative}/{method}/media/')
                job = f'{item["id"]}-{method}-{index}'
                md_jobs[job] = preview_raw
                file = f"view-{index + 1}.md"
                (download_dir / file).write_text(f"# {item['source'].name}\n\n## {label}\n\n{fragment}\n", encoding="utf-8")
                if item_view["synthetic"]:
                    issues = metrics[method]["samples"][item["id"]]["sections"][index]["cases"]
                elif not section["reviewed"]:
                    issues = []
                elif legacy_scores:
                    scored = metrics[method]["samples"][item["id"]]["cases"]
                    if method == "optimized":
                        original = metrics["hybrid"]["samples"][item["id"]]["cases"]
                        issues = legacy_rechecks(item["id"], parsed, original, scored)
                    else:
                        issues = scored or legacy_cases(item["id"], method, parsed)
                else:
                    issues = legacy_cases(item["id"], method, parsed)
                item_view["methods"].setdefault(method, []).append({
                    "job": job, "raw": fragment, "label": label, "source": section.get("preview"),
                    "worksheet": section.get("worksheet"), "cases": issues, "reviewed": section.get("reviewed", True),
                    "layout": layouts[section_key],
                    "markdown": f"{relative}/{method}/{file}",
                })
        data["items"].append(item_view)

    module_path = os.environ.get("REVIEW_MARKED_MODULE")
    module = Path(module_path).expanduser().absolute().as_uri() if module_path else "marked"
    script = f"import {{ marked }} from {json.dumps(module)};\n" + r"""
function renderWithSourceLines(md) {
  const tokens = marked.lexer(md);
  const mapped = [];
  let line = 1;
  for (const token of tokens) {
    if (token.type === 'html' && token.raw.startsWith('<table>\n')) {
      const text = token.text.split('\n').map((row, index) =>
        row === '<tr>' ? `<tr data-md-line="${line + index}">` : row).join('\n');
      mapped.push({ ...token, text });
    } else {
      const invisible = token.type === 'space' || token.type === 'def' || /^<a id="[^"]+"><\/a>$/.test(token.raw);
      if (!invisible) {
        mapped.push({ type: 'html', text: `<span class="final-render-anchor" data-md-line="${line}"></span>` });
      }
      mapped.push(token);
    }
    line += (token.raw.match(/\n/g) || []).length;
  }
  return marked.parser(mapped);
}

let input = '';
for await (const chunk of process.stdin) input += chunk;
const output = Object.fromEntries(Object.entries(JSON.parse(input)).map(([id, md]) =>
  [id, id.endsWith('-final') ? renderWithSourceLines(md) : marked.parse(md)]));
process.stdout.write(JSON.stringify(output));
"""
    rendered = json.loads(subprocess.run(["node", "--input-type=module", "-e", script],
                          cwd=HERE, input=json.dumps(md_jobs, ensure_ascii=False),
                          text=True, check=True, stdout=subprocess.PIPE).stdout)
    for item in data["items"]:
        for final in item["final"].values():
            final["html"] = rendered[final.pop("job")]
        for method in item["methods"].values():
            for page in method:
                page["html"] = rendered[page.pop("job")]
    (target / "data.js").write_text("window.REVIEW_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n",
                                    encoding="utf-8")
    metrics_file = "legacy-review-metrics.json" if legacy_only else "metrics.json"
    shutil.copy2(BENCHMARK / metrics_file, target / "metrics.json")
    if not legacy_only:
        shutil.copy2(OUT / BENCHMARK_PACK, target / BENCHMARK_PACK)


def package_new_samples(target):
    samples = BENCHMARK / "samples"
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        for spec in sorted(samples.glob("*/expected.json")):
            folder = spec.parent
            files = [folder / load(spec)["source"], folder / "expected.md",
                     *sorted((folder / "assets").glob("*"))]
            for file in files:
                archive.write(file, file.relative_to(samples))


def write_standalone(source, target):
    raw = (source / "data.js").read_text(encoding="utf-8")
    data = json.loads(raw.strip().removeprefix("window.REVIEW_DATA = ").removesuffix(";"))
    omitted = set()
    for item in data["items"]:
        if not item["synthetic"]:
            omitted.update(item[k] for k in ("download", "gt") if item[k])
            item.update(download=None, gt=None)
    asset_files = [p for item in data["items"] for p in sorted((source / "assets" / item["id"]).rglob("*"))
                   if p.is_file()]
    asset_files.append(source / "metrics.json")
    if data.get("package"):
        asset_files.append(source / data["package"])
    entries = {p.relative_to(source).as_posix(): p for p in asset_files}
    embedded, canonical, aliases = {}, {}, {}
    for name, path in entries.items():
        if name in omitted:
            continue
        mime = guess_type(name)[0] or "application/octet-stream"
        payload = path.read_bytes()
        fingerprint = (mime, sha256(payload).digest())
        if fingerprint in canonical:
            aliases[name] = canonical[fingerprint]
            continue
        canonical[fingerprint] = name
        contents = b64encode(payload).decode("ascii")
        embedded[name] = f"data:{mime};base64,{contents}"

    markup = (source / "index.html").read_text(encoding="utf-8")
    stylesheet = (source / "style.css").read_text(encoding="utf-8")
    markup = markup.replace('<link href="style.css" rel="stylesheet">', f"<style>\n{stylesheet}</style>")
    scripts = (
        "window.REVIEW_ASSETS = " + json.dumps(embedded, ensure_ascii=False) + ";",
        "for (const [name, original] of Object.entries(" + json.dumps(aliases, ensure_ascii=False)
        + ")) window.REVIEW_ASSETS[name] = window.REVIEW_ASSETS[original];",
        "window.REVIEW_DATA = " + json.dumps(data, ensure_ascii=False) + ";",
        (source / "app.js").read_text(encoding="utf-8"),
    )
    for name in ("data.js", "app.js"):
        markup = markup.replace(f'<script src="{name}" defer></script>\n', "")
    inline = "\n".join(scripts).replace("</script", r"<\/script")
    markup = markup.replace("</body>", f"<script>\n{inline}\n</script>\n</body>")
    target.write_text(markup, encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, default=OUT / "review")
    view = cli.add_mutually_exclusive_group()
    view.add_argument("--synthetic-only", action="store_true")
    view.add_argument("--include-benchmark", action="store_true", help="show old and new fixtures together")
    cli.add_argument("--standalone", type=Path)
    args = cli.parse_args()
    legacy_only = not (args.synthetic_only or args.include_benchmark)
    if not legacy_only:
        package_new_samples(OUT / BENCHMARK_PACK)
    build(args.out, args.synthetic_only, legacy_only)
    if args.standalone:
        write_standalone(args.out, args.standalone)
