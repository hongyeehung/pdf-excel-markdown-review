"""Layout recovery for born-digital, mixed and scanned PDF pages."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import math
import re
import subprocess
import unicodedata

import pdfplumber
import pypdfium2

from .model import Block, Kind, Relation
from .native_text import group_inline_heading_bodies, inline_heading
from .ocr import engine_available, read_image
from .page_layout import assign_parallel_sections, column_for, parallel_table_gutter
from .scanned_graphics import (
    confident_text, exclude_text_regions, graphic_assets, graphic_regions, mask_graphics,
    retain_clear_text, split_wide_lines, supplemental_regions,
)
from .scanned_tables import recover_grids
from .scanned_text import scan_paragraphs


def box(obj):
    return tuple(round(obj[key], 2) for key in ("x0", "top", "x1", "bottom"))


def union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def distance(a, b):
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0),
                      max(a[1] - b[3], b[1] - a[3], 0))


def contains(rect, point_box, tolerance=0):
    x = (point_box[0] + point_box[2]) / 2
    y = (point_box[1] + point_box[3]) / 2
    return rect[0] - tolerance <= x <= rect[2] + tolerance and rect[1] - tolerance <= y <= rect[3] + tolerance


def normalize(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def native_table(table):
    x = sorted({coord for cell in table.cells for coord in (cell[0], cell[2])})
    y = sorted({coord for cell in table.cells for coord in (cell[1], cell[3])})
    cells = []
    for coord, values in zip(table.rows, table.extract()):
        for rect, value in zip(coord.cells, values):
            if rect is None:
                continue
            left, top, right, bottom = rect
            cells.append((y.index(top), x.index(left), y.index(bottom) - y.index(top),
                          x.index(right) - x.index(left), rect, value or ""))
    return {"bbox": table.bbox, "shape": (len(y) - 1, len(x) - 1), "cells": cells,
            "columns": [(v - x[0]) / (x[-1] - x[0]) for v in x], "method": "ruled_grid"}


def contains_box(outer, inner, tolerance=0):
    return (outer[0] - tolerance <= inner[0] and outer[1] - tolerance <= inner[1]
            and outer[2] + tolerance >= inner[2] and outer[3] + tolerance >= inner[3])


def recover_top_row_edges(page, grid):
    """Repair missing outer cells when a page-top table rule stops just short."""
    height, width = grid["shape"]
    left, top, right, _ = grid["bbox"]
    if height < 2 or width < 3 or top > page.height * 0.23:
        return
    covered = {col for row, start, _, span, _, _ in grid["cells"] if row == 0
               for col in range(start, start + span)}
    missing = {0, width - 1} - covered
    candidates = {col: (bounds[0], top, bounds[2], bounds[1])
                  for row, col, _, span, bounds, _ in grid["cells"]
                  if row == 1 and span == 1 and col in missing}
    if not candidates:
        return
    bottom = max(bounds[3] for bounds in candidates.values())
    x0, y0, x1, y1 = page.bbox
    first_row = page.crop((max(x0, left - 1), max(y0, top - 1),
                           min(x1, right + 1), min(y1, bottom + 1)))
    # Retry only this row and only fill cells with the same bounds as the grid below.
    repaired = {}
    for table in first_row.find_tables({"intersection_x_tolerance": 10}):
        for bounds, value in zip(table.rows[0].cells, table.extract()[0]):
            if bounds is None or not value or not value.strip():
                continue
            for col, expected in candidates.items():
                if all(abs(actual - target) <= 0.75 for actual, target in zip(bounds, expected)):
                    repaired[col] = (0, col, 1, 1, expected, value)
                    break
    if repaired:
        grid["cells"] = sorted([*grid["cells"], *repaired.values()], key=lambda cell: cell[:2])
        grid["cell_data"] = {(0, col): {"method": "ruled_edge_retry"} for col in repaired}


def page_grids(page):
    grids = [native_table(table) for table in page.find_tables()]
    for grid in grids:
        recover_top_row_edges(page, grid)
    # Page breaks can leave just one data row at the top, with slightly broken rulings.
    for found in page.find_tables({"intersection_tolerance": 5}):
        if len(found.rows) != 1 or len(found.columns) < 3 or found.bbox[1] > page.height * 0.23:
            continue
        recovered = native_table(found)
        narrower = [grid for grid in grids if contains_box(recovered["bbox"], grid["bbox"], 2)
                    and recovered["shape"][1] > grid["shape"][1]]
        if narrower or not any(contains_box(grid["bbox"], recovered["bbox"], 2) for grid in grids):
            grids = [grid for grid in grids if grid not in narrower]
            recovered["method"] = "relaxed_grid_intersections"
            grids.append(recovered)
    return [
        grid for grid in grids
        if not (grid["shape"][0] == 1 and grid["bbox"][2] - grid["bbox"][0] < page.width * 0.1
                and any(outer is not grid and outer["shape"][0] >= 3
                        and contains_box(outer["bbox"], grid["bbox"]) for outer in grids))
    ]


def horizontal_tables(page, words, existing):
    """Recover tables with a shaded header and aligned horizontal row rules."""
    for rect in page.rects:
        x0, top, x1, bottom = box(rect)
        width = x1 - x0
        if not rect["fill"] or width < 100 or not 10 <= bottom - top <= 40:
            continue
        if any(contains(item["bbox"], (x0, top, x1, bottom)) for item in existing):
            continue
        rules = sorted({
            round(line["top"], 2) for line in page.horizontal_edges
            if abs(line["x0"] - x0) < 3 and abs(line["x1"] - x1) < 3
            and 2 < line["top"] - bottom < page.height * 0.65
        })
        if not rules or rules[0] - bottom > 45:
            continue
        cuts = [top, bottom, rules[0]]
        for rule in rules[1:]:
            if not 0.65 <= (rule - cuts[-1]) / (cuts[2] - bottom) <= 1.55:
                break
            cuts.append(rule)
        rows = []
        for start, end in zip(cuts, cuts[1:]):
            row = [w for w in words if contains((x0, start, x1, end), box(w))]
            rows.append(sorted(row, key=lambda item: item["x0"]))
        if len(rows) < 3 or not all(rows):
            continue
        starts = []
        for word in rows[0]:
            x = word["x0"]
            if sum(any(abs(w["x0"] - x) < 4 for w in row) for row in rows[1:]) >= len(rows) - 2:
                starts.append(x)
        if len(starts) < 2 or min(b - a for a, b in zip(starts, starts[1:])) < 18:
            continue
        x = [x0, *(value - 4 for value in starts[1:]), x1]
        cells = []
        for row_index, row in enumerate(rows):
            for col, (left, right) in enumerate(zip(x, x[1:])):
                value = " ".join(w["text"] for w in row if left <= w["x0"] < right)
                cells.append((row_index, col, 1, 1,
                              (left, cuts[row_index], right, cuts[row_index + 1]), value))
        yield {"bbox": (x0, top, x1, cuts[-1]), "shape": (len(rows), len(starts)),
               "cells": cells, "columns": [(v - x0) / width for v in x],
               "method": "horizontal_rules_and_alignment"}


def layout_order(items, width, height, table_gutter=None):
    """Find a central gutter supported by simultaneous content on both sides."""
    if table_gutter is not None:
        sides = {item.id: column_for(item, table_gutter) for item in items}
        left = {key for key, value in sides.items() if value == "left"}
        right = {key for key, value in sides.items() if value == "right"}
        return order_columns(items, left, right), table_gutter
    if len(items) < 6:
        return sorted(items, key=lambda item: (item.bbox[1], item.bbox[0])), None
    best = None
    for fraction in (0.50, 0.46, 0.54, 0.42, 0.58, 0.38, 0.62):
        cut = width * fraction
        left = [item for item in items if item.bbox[2] < cut - width * 0.007]
        right = [item for item in items if item.bbox[0] > cut + width * 0.007]
        if min(len(left), len(right)) < 3:
            continue
        on_both = [
            (left_block, right_block) for left_block in left for right_block in right
            if max(left_block.bbox[1], right_block.bbox[1])
            <= min(left_block.bbox[3], right_block.bbox[3]) + height * 0.012
        ]
        left_overlap = len({a.id for a, _ in on_both})
        right_overlap = len({b.id for _, b in on_both})
        if min(left_overlap, right_overlap) < 3:
            continue
        score = min(left_overlap, right_overlap) + len(left + right) * 0.4
        if best is None or score > best[0]:
            best = score, cut, {item.id for item in left}, {item.id for item in right}
    if best is None:
        return sorted(items, key=lambda item: (item.bbox[1], item.bbox[0])), None
    _, cut, left, right = best
    return order_columns(items, left, right), round(cut, 2)


def order_columns(items, left, right):
    key = lambda block: (block.bbox[1], block.bbox[0])
    spanning = sorted((item for item in items if item.id not in left | right), key=key)
    bank = [item for item in items if item.id in left | right]
    ordered = []
    for divider in spanning:
        ahead = [item for item in bank if item.bbox[1] < divider.bbox[1]]
        bank = [item for item in bank if item.bbox[1] >= divider.bbox[1]]
        ordered.extend(sorted(ahead, key=lambda item: (item.id in right, *key(item))))
        ordered.append(divider)
    ordered.extend(sorted(bank, key=lambda item: (item.id in right, *key(item))))
    return ordered


def vector_figures(page, tables):
    candidates = []
    for element in page.lines + page.rects + page.curves:
        bounds = box(element)
        width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        if width > 0.53 * page.width or height > 0.8 * page.height:
            continue
        if any(contains(table, bounds, 1) for table in tables):
            continue
        if width + height >= 2:
            candidates.append(bounds)
    # Cluster intersecting/nearby vector primitives, including line-only diagrams.
    clusters = []
    for bounds in candidates:
        matches = [i for i, (rect, _) in enumerate(clusters) if distance(bounds, rect) <= 4]
        count = 1 + sum(clusters[index][1] for index in matches)
        bounds = union([bounds, *(clusters[index][0] for index in matches)])
        for index in reversed(matches):
            clusters.pop(index)
        clusters.append((bounds, count))
    return [
        bounds for bounds, hits in clusters
        if hits >= 4 and bounds[2] - bounds[0] >= 22 and bounds[3] - bounds[1] >= 22
    ]


def crop_image(render_page, bounds, max_pixels):
    width, height = render_page.get_size()
    x0, top, x1, bottom = bounds
    scale = min(3, max_pixels / max(x1 - x0, bottom - top))
    bitmap = render_page.render(scale=scale, crop=(max(x0, 0), max(height - bottom, 0),
                                                   max(width - x1, 0), max(top, 0)))
    try:
        return bitmap.to_pil().copy()
    finally:
        bitmap.close()


def text_kind(text, size, average_size):
    if re.match(r"^\[\d+\]\s", text):
        return Kind.FOOTNOTE
    if re.match(r"^(?:Fig(?:ure)?\.?\s*\d|图\s*\d)", text, flags=re.I):
        return Kind.CAPTION
    if re.fullmatch(r"(?:Page\s+\d+\s+of\s+\d+|\d+\s*/\s*\d+)", text, flags=re.I):
        return Kind.FOOTER
    if size > average_size * 1.2 or re.match(r"^(?:\d+(?:\.\d+){1,5}\s|Section\s+[A-Z]\b)", text):
        return Kind.HEADING
    return Kind.TEXT


def word_lines(words):
    lines = []
    # Keep different columns on one baseline separate where the whitespace exceeds glyph scale.
    for row in pdfplumber.utils.cluster_objects(words, lambda word: word["top"], 3):
        line = []
        for word in sorted(row, key=lambda item: item["x0"]):
            if line and word["x0"] - line[-1]["x1"] > max(22, word.get("height", 10) * 2.5):
                lines.append(line)
                line = []
            line.append(word)
        if line:
            lines.append(line)
    return lines


def native_lines(page):
    upright = page.filter(lambda item: item["object_type"] != "char" or item["upright"])
    lines = word_lines(upright.extract_words(return_chars=True))
    for bottom_to_top in (True, False):
        rotated = page.filter(lambda item: item["object_type"] == "char" and not item["upright"]
                              and (item["matrix"][1] > 0) == bottom_to_top)
        words = rotated.extract_words(line_dir_rotated="ltr",
                                      char_dir_rotated="btt" if bottom_to_top else "ttb")
        for column in pdfplumber.utils.cluster_objects(words, lambda word: word["x0"], 3):
            line = []
            for word in sorted(column, key=lambda word: word["top"], reverse=bottom_to_top):
                if line and distance(box(line[-1]), box(word)) > 12:
                    lines.append(line)
                    line = []
                line.append(word)
            if line:
                lines.append(line)
    return lines


def inline_heading_boxes(line, title):
    """Use glyph bounds even when the heading and prose are a single PDF word."""
    heading = "".join(title.split())
    glyphs = [char for word in line for char in word["chars"] if char["text"].strip()]
    if not "".join(char["text"] for char in glyphs).startswith(heading):
        return None
    offset = 0
    for index, char in enumerate(glyphs[:-1], 1):
        offset += len(char["text"])
        if offset >= len(heading):
            if offset == len(heading):
                return union([box(item) for item in glyphs[:index]]), union([box(item) for item in glyphs[index:]])
            break
    return None


def add_table(doc, section, identifier, source, table):
    block = doc.add(Block(identifier, Kind.TABLE, source, data={
        "shape": table["shape"], "cells": [], "columns": table["columns"], "method": table["method"]
    }), section)
    for row, col, rowspan, colspan, rect, value in table["cells"]:
        cell = doc.add(Block(f"{identifier}-r{row + 1}c{col + 1}", Kind.CELL,
                             {**source, "bbox": rect}, value,
                             {"row": row, "col": col, "rowspan": rowspan, "colspan": colspan,
                              **table.get("cell_data", {}).get((row, col), {})}), block)
        block.data["cells"].append(cell.id)
    return block


def read_scan(image, languages):
    lines = read_image(image, languages, 11)
    try:
        grids = recover_grids(image, lines, languages)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        return lines, [], [], ("scan_table_recovery_failed", str(exc))
    evidence = list(confident_text(lines))
    regions = [] if grids else list(exclude_text_regions(image, graphic_regions(image), evidence))
    if not any(kind != "square" for _, kind in regions):
        regions = []
    protected = [(grid.bbox, "table") for grid in grids] + regions
    extra = list(supplemental_regions(image, protected, evidence))
    graphics = list(graphic_assets(image, regions + extra))
    if not regions:
        return lines, grids, graphics, None
    try:
        clean = read_image(mask_graphics(image, regions), languages, 3)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        return lines, grids, graphics, ("scan_graphic_ocr_failed", str(exc))
    text_lines = [line for line in split_wide_lines(clean)
                  if any(char.isalnum() for word in line for char in word["text"])]
    return retain_clear_text(text_lines, evidence, regions), grids, graphics, None


def ocr_scan_table(grid, pixel_box):
    x0, y0, x1, y1 = grid.bbox
    return {
        "bbox": pixel_box(grid.bbox),
        "shape": (len(grid.y) - 1, len(grid.x) - 1),
        "columns": [(x - x0) / (x1 - x0) for x in grid.x],
        "method": grid.method,
        "cells": [(cell.row, cell.col, 1, cell.colspan, pixel_box(cell.bbox), cell.text) for cell in grid.cells],
        "cell_data": {
            (cell.row, cell.col): {
                "method": cell.method,
                "ocr_score": round(sum(cell.scores) / len(cell.scores), 1) if cell.scores else None,
                "page_ocr_candidate": cell.page_ocr_text,
                **({"before_cell_retry": cell.before_retry} if cell.before_retry is not None else {}),
            }
            for cell in grid.cells
        },
    }


def page_links(doc, blocks):
    figures = [block for block in blocks if block.kind == Kind.FIGURE]
    for block in blocks:
        if block.kind == Kind.CAPTION and figures:
            nearest = min(figures, key=lambda figure: distance(block.bbox, figure.bbox))
            gap = distance(block.bbox, nearest.bbox)
            if gap < 38:
                doc.link(block, Relation.CAPTION_OF, nearest, method="nearest_figure", gap=round(gap, 2))
        qualifier = re.match(r"^([A-Z][A-Z\d]*(?:-[A-Z\d]+)+)\s*[:：]", block.text)
        if block.kind == Kind.TEXT and qualifier:
            key = normalize(qualifier[1])
            candidates = [doc.nodes[cell_id] for table in blocks if table.kind == Kind.TABLE
                          for cell_id in table.data["cells"]]
            for cell in candidates:
                if normalize(cell.text) == key:
                    block.kind = Kind.FOOTNOTE
                    doc.link(block, Relation.NOTE_FOR, cell, method="explicit_model_prefix", key=qualifier[1])
            continue
        if block.kind != Kind.FOOTNOTE:
            continue
        marker = re.match(r"^\[\d+\]", block.text).group()
        for candidate in blocks:
            targets = [doc.nodes[key] for key in candidate.data["cells"]] if candidate.kind == Kind.TABLE else [candidate]
            for target in targets:
                if target.kind in {Kind.CELL, Kind.TEXT} and marker in target.text:
                    doc.link(block, Relation.NOTE_FOR, target, marker=marker)


def adjacent_tables(doc, previous, current):
    if not previous or not current:
        return
    before = max(previous, key=lambda table: (table.bbox[3], table.bbox[2] - table.bbox[0]))
    after = min(current, key=lambda table: (table.bbox[1], table.bbox[0] - table.bbox[2]))
    before_width = before.bbox[2] - before.bbox[0]
    if (before.bbox[3] > before.source["height"] * 0.88
            and after.bbox[1] < after.source["height"] * 0.23
            and before.data["shape"][1] == after.data["shape"][1]
            and abs(before.bbox[0] - after.bbox[0]) < before_width * 0.03
            and abs(before.bbox[2] - after.bbox[2]) < before_width * 0.03
            and max(abs(a - b) for a, b in zip(before.data["columns"], after.data["columns"])) < 0.027):
        doc.link(before, Relation.CONTINUES, after, method="page_boundary_and_aligned_grid")

    # Use uniquely identifying values in identically named columns across adjacent pages.
    def indexed_columns(table):
        headers = {}
        values = defaultdict(list)
        for key in table.data["cells"]:
            cell = doc.nodes[key]
            column = cell.data["col"]
            if cell.data["row"] == 0 and cell.data["colspan"] == 1 and cell.text:
                headers[column] = normalize(cell.text)
            elif re.fullmatch(r"[A-Za-z][A-Za-z\d_-]*[-_]\d+[\w-]*", cell.text.strip()):
                values[column].append(cell)
        return {
            header: {normalize(cell.text): cell for cell in values[col]}
            for col, header in headers.items()
            if list(headers.values()).count(header) == 1
            and len(values[col]) == len({normalize(cell.text) for cell in values[col]})
        }

    for left in previous:
        for right in current:
            left_index, right_index = indexed_columns(left), indexed_columns(right)
            for header in left_index.keys() & right_index.keys():
                matched = sorted(left_index[header].keys() & right_index[header].keys())
                if len(matched) >= 2:
                    for key in matched:
                        target = right_index[header][key]
                        doc.link(left_index[header][key], Relation.REFERENCES, target,
                                 method="shared_unique_column_key", header=header, key=target.text)


def parse_pdf(path, doc, *, ocr=True, languages="chi_sim+eng", workers=3):
    enabled = ocr and engine_available(languages)
    if ocr and not enabled:
        doc.warn("ocr_engine_or_languages_unavailable", languages=languages)
    pending = []
    pages = []
    with (pdfplumber.open(path) as pdf, pypdfium2.PdfDocument(path) as rendered,
          ThreadPoolExecutor(max_workers=workers) as pool):
        def queue_ocr(section, blocks, rect, image, figure=None):
            # Keep only a small number of full-resolution bitmaps in the worker queue.
            backlog = workers * 2
            if len(pending) >= backlog:
                pending[-backlog][4].exception()
            task = (pool.submit(read_image, image, languages, 3) if figure is not None
                    else pool.submit(read_scan, image, languages))
            pending.append((section, blocks, rect, image.size, task, figure))

        header_counts = Counter()
        for page in pdf.pages[:4]:
            for table in page.find_tables():
                if table.bbox[1] < page.height * 0.1:
                    header_counts[normalize(table.extract()[0][0] or "")] += 1
        running_tables = {key for key, count in header_counts.items() if key and count >= 2}
        for page in pdf.pages:
            number = page.page_number
            source = {"page": number, "width": page.width, "height": page.height}
            section = doc.add(Block(f"p{number}", Kind.PAGE,
                                    {**source, "bbox": page.bbox}, f"第 {number} 页"))
            blocks = []
            pages.append((section, blocks))

            def add(kind, rect, text="", *, defer=False, **data):
                block = Block(f"p{number}-b{len(blocks) + 1}", kind,
                              {**source, "bbox": rect}, text, data)
                blocks.append(block)
                return block if defer else doc.add(block, section)

            content = page.dedupe_chars(tolerance=0.7)
            words = content.extract_words()
            tables = []
            for table in page_grids(page):
                bounds = table["bbox"]
                values = [cell[-1] for cell in table["cells"] if cell[-1].strip()]
                if not values or (len(values) == 1 and (
                        table["shape"][0] != 1 or table["shape"][1] < 3
                        or bounds[1] > page.height * 0.23 or bounds[2] - bounds[0] < page.width * 0.45)):
                    continue
                tables.append(table)
                if bounds[1] < page.height * 0.1 and normalize(values[0]) in running_tables:
                    add(Kind.HEADER, bounds, " ".join(values), method="repeated_grid_header")
                else:
                    blocks.append(add_table(doc, section, f"p{number}-b{len(blocks) + 1}",
                                            {**source, "bbox": bounds}, table))
            for table in horizontal_tables(page, words, tables):
                tables.append(table)
                blocks.append(add_table(doc, section, f"p{number}-b{len(blocks) + 1}",
                                        {**source, "bbox": table["bbox"]}, table))
            table_boxes = [table["bbox"] for table in tables]
            lines = [
                [word for word in line if not any(contains(rect, box(word)) for rect in table_boxes)]
                for line in native_lines(content)
            ]
            lines = [line for line in lines if line]
            sizes = sorted(word["height"] for line in lines for word in line if word["upright"])
            typical = sizes[len(sizes) // 2] if sizes else 10
            raster_only = sum(len(w["text"]) for w in words) < 24
            for line in lines:
                rect = union([box(word) for word in line])
                text = " ".join(word["text"] for word in line)
                size = max(min(word["height"], 100) if word["upright"] else word["width"] for word in line)
                kind = text_kind(text, size, typical)
                data = {"method": "native_text", "direction": line[0]["direction"]}
                if not raster_only and kind == Kind.HEADING and line[0]["upright"] and data["direction"] == "ltr":
                    if (split := inline_heading(text)) and (bounds := inline_heading_boxes(line, split[0])):
                        data["inline_heading_boxes"] = bounds
                add(kind, rect, text, defer=not raster_only, **data)

            section.data["native_words"] = len(words)
            section.data["route"] = "page_ocr" if raster_only else "native"
            render_page = rendered[number - 1]
            try:
                if raster_only:
                    if enabled:
                        image = crop_image(render_page, page.bbox, 3200)
                        queue_ocr(section, blocks, page.bbox, image)
                    else:
                        doc.warn("page_requires_ocr", page=number)
                figures = [(box(item), "raster_image") for item in page.images]
                if not raster_only:
                    figures.extend((rect, "vector_geometry") for rect in vector_figures(page, table_boxes))
                for rect, method in figures:
                    rect = (max(0, rect[0]), max(0, rect[1]),
                            min(page.width, rect[2]), min(page.height, rect[3]))
                    if rect[2] - rect[0] < 12 or rect[3] - rect[1] < 12:
                        continue
                    image = crop_image(render_page, rect, 1450)
                    binary = BytesIO()
                    image.save(binary, format="PNG")
                    if (raster_only and (rect[2] - rect[0]) >= page.width * .9
                            and (rect[3] - rect[1]) >= page.height * .9):
                        if "scan_reference" not in section.data:
                            section.data["scan_reference"] = doc.asset(binary.getvalue(), ".png")
                        continue
                    figure = add(Kind.FIGURE, rect, asset=doc.asset(binary.getvalue(), ".png"), method=method)
                    if not raster_only and method == "raster_image":
                        if enabled:
                            queue_ocr(section, blocks, rect, image, figure)
                        else:
                            doc.warn("figure_ocr_skipped", page=number, block=figure.id)
            finally:
                render_page.close()
                page.close()

        for section, blocks, rect, pixels, task, figure in pending:
            try:
                result = task.result()
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
                doc.warn("ocr_failed", page=section.source["page"], error=str(exc))
                continue
            sx, sy = (rect[2] - rect[0]) / pixels[0], (rect[3] - rect[1]) / pixels[1]

            def pixel_box(bounds):
                return tuple(round(value, 2) for value in (
                    rect[0] + sx * bounds[0], rect[1] + sy * bounds[1],
                    rect[0] + sx * bounds[2], rect[1] + sy * bounds[3],
                ))

            grids, graphics = [], []
            if figure is None:
                lines, grids, graphics, error = result
                section.data["ocr_raw_lines"] = len(lines)
                section.data["ocr_raw_lines_below_65"] = sum(
                    sum(word["confidence"] for word in line) / len(line) < 65 for line in lines
                )
                if error:
                    code, message = error
                    doc.warn(code, page=section.source["page"], error=message)
                for grid in grids:
                    table = ocr_scan_table(grid, pixel_box)
                    block = add_table(doc, section, f"{section.id}-b{len(blocks) + 1}",
                                      {**section.source, "bbox": table["bbox"]}, table)
                    blocks.append(block)
                    doc.warn("scanned_table_review", page=section.source["page"], block=block.id,
                             cells_below_65=sum(sum(cell.scores) / len(cell.scores) < 65
                                                for cell in grid.cells if cell.scores),
                             ocr_disagreements=sum(bool(cell.page_ocr_text) and cell.page_ocr_text != cell.text
                                                   for cell in grid.cells))
                if graphics:
                    section.data["scan_graphic_regions"] = len(graphics)
                    labels = {"photo": "扫描页照片", "diagram": "扫描页浅色插图", "square": "扫描页高对比方形图",
                              "illustration": "扫描页产品图或照片"}
                    for bounds, kind, payload, suffix in graphics:
                        method = "raster_visual_region" if kind == "illustration" else "raster_graphic_region"
                        block = Block(f"{section.id}-b{len(blocks) + 1}", Kind.FIGURE,
                                      {**section.source, "bbox": pixel_box(bounds)},
                                      data={"method": method, "graphic_type": kind,
                                            "alt": labels[kind], "asset": doc.asset(payload, suffix)})
                        blocks.append(doc.add(block, section))
            else:
                lines = result
            recovered = []
            excluded = [grid.bbox for grid in grids] + [bounds for bounds, kind, _, _ in graphics
                                                        if kind != "illustration"]
            for line in lines:
                if excluded:
                    line = [word for word in line if not any(contains(bounds, word["bbox"]) for bounds in excluded)]
                if not line:
                    continue
                bounds = union([w["bbox"] for w in line])
                bbox = pixel_box(bounds)
                text = " ".join(word["text"] for word in line)
                score = round(sum(word["confidence"] for word in line) / len(line), 1)
                recovered.append({"text": text, "bbox": bbox, "ocr_score": score})
            if not recovered or any(item["ocr_score"] < 65 for item in recovered):
                doc.warn("ocr_review", page=section.source["page"], block=figure.id if figure else section.id,
                         lines=len(recovered), below_65=sum(item["ocr_score"] < 65 for item in recovered))
            if figure is not None:
                figure.text = "\n".join(item["text"] for item in recovered)
                figure.data["ocr"] = recovered
            else:
                boundaries = [block.bbox for block in blocks if block.kind in {Kind.TABLE, Kind.FIGURE}]
                for paragraph in scan_paragraphs(recovered, boundaries):
                    bounds = union([line["bbox"] for line in paragraph])
                    text = " ".join(line["text"] for line in paragraph)
                    score = round(sum(line["ocr_score"] for line in paragraph) / len(paragraph), 1)
                    metadata = {"method": "page_ocr", "ocr_score": score}
                    if len(paragraph) > 1:
                        metadata["ocr_lines"] = paragraph
                    block = Block(f"{section.id}-b{len(blocks) + 1}", Kind.TEXT,
                                  {**section.source, "bbox": bounds}, text, metadata)
                    blocks.append(doc.add(block, section))

    def header_signature(text):
        return normalize(re.sub(r"\s+\|\s*\d+$", "", text))

    repeated = Counter()
    for section, blocks in pages:
        repeated.update({
            header_signature(block.text) for block in blocks if block.kind in {Kind.TEXT, Kind.HEADING}
            and block.bbox[1] < section.source["height"] * 0.085
            and block.data.get("method") == "native_text"
        })
    previous = []
    for section, blocks in pages:
        for block in blocks:
            if (block.kind in {Kind.TEXT, Kind.HEADING}
                    and block.bbox[1] < section.source["height"] * 0.085
                    and repeated[header_signature(block.text)] >= max(2, len(pages) * 0.65)):
                block.kind = Kind.HEADER
        content = [item for item in blocks if item.kind not in {Kind.HEADER, Kind.FOOTER}]
        width, height = section.source["width"], section.source["height"]
        table_gutter = parallel_table_gutter(content, width) if section.data["route"] == "page_ocr" else None
        order, gutter = layout_order(content, width, height, table_gutter)
        if table_gutter is not None:
            order = assign_parallel_sections(doc, section, order, table_gutter)
        headers = [item for item in blocks if item.kind == Kind.HEADER]
        footers = [item for item in blocks if item.kind == Kind.FOOTER]
        if section.data["route"] == "native":
            order = group_inline_heading_bodies(order)
            for item in headers + order + footers:
                if item.id not in doc.nodes:
                    doc.add(item, section)
        section.data["gutter"] = gutter
        doc.order(section, headers + order + footers)
        page_links(doc, order)
        tables = [item for item in order if item.kind == Kind.TABLE]
        adjacent_tables(doc, previous, tables)
        previous = tables
    return doc
