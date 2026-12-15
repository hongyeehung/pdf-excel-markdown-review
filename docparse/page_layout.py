"""Column evidence and relationships for PDF pages with parallel table sections."""

import re
from statistics import median

from .model import Kind, Relation


_TABLE_LABEL = re.compile(
    r"\b(?:parameters|specifications|characteristics|data sheet|table\s*\d+)\b|参数(?:表)?|规格表|性能表|表\s*\d+",
    re.IGNORECASE,
)
_MODEL_TITLE = re.compile(r"[A-Z]{2,}[A-Z0-9]*\d[A-Z0-9]*\s*-\s*\d[A-Z0-9 -]*")


def parallel_table_gutter(blocks, width):
    """Find a physical gap between broad, vertically aligned tables."""
    tables = sorted((block for block in blocks if block.kind == Kind.TABLE and
                     block.bbox[2] - block.bbox[0] >= .22 * width), key=lambda block: block.bbox[0])
    choices = []
    for i, first in enumerate(tables):
        x0, y0, right, bottom = first.bbox
        for second in tables[i + 1:]:
            left, top, x1, y1 = second.bbox
            cut = (right + left) / 2
            shared_height = min(bottom, y1) - max(y0, top)
            if (.004 * width <= left - right <= .18 * width and .35 * width <= cut <= .65 * width
                    and shared_height >= .6 * min(bottom - y0, y1 - top)):
                choices.append((shared_height, right - x0 + x1 - left, cut))
    return round(max(choices)[2], 2) if choices else None


def column_for(block, gutter):
    left, _, right, _ = block.bbox
    margin = .03 * (right - left)
    if right <= gutter + margin:
        return "left"
    if left >= gutter - margin:
        return "right"
    return "spanning"


def matching_table_title(table, candidates):
    left, top, right, _ = table.bbox
    ranked = []
    for title in candidates:
        x0, y0, x1, y1 = title.bbox
        overlap = min(right, x1) - max(left, x0)
        ratio = overlap / max(1, min(right - left, x1 - x0))
        gap = top - y1
        if y0 < top and ratio >= .7 and -2 <= gap <= min(2.5 * (y1 - y0), table.source["height"] * .04):
            ranked.append((abs(gap), -ratio, title.id, title))
    return min(ranked, default=(0, 0, "", None))[-1]


def scan_section_heading(block, typical_height, figures):
    text = block.text
    if block.kind == Kind.HEADING:
        return True
    if block.kind != Kind.TEXT or block.data.get("ocr_lines") or _TABLE_LABEL.search(text):
        return False
    left, top, right, bottom = block.bbox
    if any(x <= left and y <= top and r >= right and b >= bottom for x, y, r, b in figures):
        return False
    words = re.findall(r"[^\W\d_]{2,}", text)
    name = len(words) >= 2 and sum(map(len, words)) >= 11 and not text.endswith((":", "："))
    return (text.isupper() and (name or _MODEL_TITLE.fullmatch(text)) and len(text) <= 88
            and bottom - top >= 1.55 * typical_height)


def assign_parallel_sections(doc, page, ordered, gutter):
    """Wire each table to a nearby title and assign same-column content to its heading."""
    columns = {block.id: column_for(block, gutter) for block in ordered}
    page.data["layout_columns"] = columns
    captions = [block for block in ordered if block.kind in {Kind.TEXT, Kind.HEADING}
                and not block.data.get("ocr_lines") and len(block.text) <= 80 and _TABLE_LABEL.search(block.text)]
    table_titles = {}
    for table in (block for block in ordered if block.kind == Kind.TABLE):
        lane = columns[table.id]
        title = matching_table_title(table, [item for item in captions if columns[item.id] == lane])
        if title is None:
            continue
        captions.remove(title)
        title.kind = Kind.HEADING
        doc.link(title, Relation.TABLE_TITLE_OF, table, scope=page.id, column=lane,
                 method="same_column_and_vertical_gap", gap=round(table.bbox[1] - title.bbox[3], 2))
        table_titles[table.id] = title

    heights = [block.bbox[3] - block.bbox[1] for block in ordered
               if block.kind == Kind.TEXT and not block.data.get("ocr_lines")]
    figures = [block.bbox for block in ordered if block.kind == Kind.FIGURE]
    titles = {title.id for title in table_titles.values()}
    typical = min(median(heights), page.source["height"] * .017) if heights else page.source["height"] * .01
    first_table = {lane: min(block.bbox[1] for block in ordered
                             if block.kind == Kind.TABLE and columns[block.id] == lane)
                   for lane in {columns[block.id] for block in ordered if block.kind == Kind.TABLE}
                   if lane != "spanning"}
    primary_headings = set()
    for lane, table_top in first_table.items():
        candidates = [block for block in ordered if columns[block.id] == lane and block.id not in titles
                      and block.bbox[3] <= table_top and scan_section_heading(block, typical, figures)]
        if candidates:
            heading = max(candidates, key=lambda block: (block.bbox[3] - block.bbox[1], -block.bbox[1]))
            primary_headings.add(heading.id)

    parents = {}
    for block in ordered:
        lane = columns[block.id]
        if lane == "spanning":
            parents.clear()
        if block.id in primary_headings:
            block.kind = Kind.HEADING
            parents[lane] = block
        elif lane in parents:
            doc.link(block, Relation.BELONGS_TO_SECTION, parents[lane], scope=page.id,
                     column=lane, method="preceding_heading_in_column")

    result = []
    for block in ordered:
        if block.id in table_titles:
            result.append(table_titles[block.id])
        if block.id not in titles:
            result.append(block)
    return result
