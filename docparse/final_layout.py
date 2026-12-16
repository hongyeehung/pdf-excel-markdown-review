"""Join PDF page fragments for the document-level Markdown export."""

from dataclasses import replace
import re

from .model import Kind, Relation


_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)+\s*[A-Za-z\u3400-\u9fff][^：:]{0,47}[：:])\s*(.*)$")
_NEW_ITEM = re.compile(r"^(?:[•▪◦●◆]|[（(]?\d+[）).、]|[^：:]{1,22}[：:])")
_HAN = re.compile(r"[\u3400-\u9fff]")


def _merge_signature(cell):
    return cell.source["page"], cell.data["row"], cell.data["rowspan"]


def table_continuations(doc):
    """Track physical page links and the source cells of supported carryovers."""
    links = [(doc.nodes[edge["from"]], doc.nodes[edge["to"]])
             for edge in doc.edges if edge["type"] == Relation.CONTINUES]
    views, origins = {}, {}
    for before, after in sorted(links, key=lambda pair: pair[1].source["page"]):
        before_rows, before_columns = before.data["shape"]
        _, after_columns = after.data["shape"]
        if before_columns != after_columns or after.source["page"] != before.source["page"] + 1:
            continue
        views.setdefault(before.id, {})["nextTable"] = after.id
        view = views.setdefault(after.id, {})
        view["previousTable"] = before.id
        tail = {}
        for key in before.data["cells"]:
            cell = doc.nodes[key]
            span = cell.data
            if span["row"] + span["rowspan"] == before_rows:
                tail[span["col"], span["colspan"]] = cell

        following, candidates = set(), []
        for key in after.data["cells"]:
            cell = doc.nodes[key]
            span = cell.data
            position = span["col"], span["colspan"]
            if span["row"] == 1 and cell.text.strip():
                following.add(position)
            if span["row"] != 0 or cell.text.strip() or position not in tail:
                continue
            previous = tail[position]
            origin = origins.get(previous.id, previous)
            if not origin.text.strip() or origin.data["rowspan"] < 2:
                continue
            if max(abs(cell.bbox[x] - previous.bbox[x]) for x in (0, 2)) <= 3:
                candidates.append((cell, origin))

        def closes_together(cell, origin):
            col, span = cell.data["col"], cell.data["colspan"]
            if (col, span) not in following:
                return False
            return any(other.data["rowspan"] == 1
                       and (other.data["col"], other.data["colspan"]) in following
                       and (other.data["col"] == col + span
                            or other.data["col"] + other.data["colspan"] == col)
                       and _merge_signature(root) == _merge_signature(origin)
                       for other, root in candidates)

        carry = []
        for cell, origin in candidates:
            if cell.data["rowspan"] == 1 and not closes_together(cell, origin):
                continue
            origins[cell.id] = origin
            carry.append({"cell": cell.id, "origin": origin.id, "col": cell.data["col"],
                          "text": origin.text, "page": origin.source["page"]})
        if carry:
            view["continuedCells"] = carry
    return views


def joined_table(doc, first, views):
    """Place page-local cells into one grid and extend the original merged cells."""
    start = 0
    cells = {}
    table = first
    while table is not None:
        view = views.get(table.id, {})
        carried = {entry["cell"]: entry["origin"] for entry in view.get("continuedCells", [])}
        for key in table.data["cells"]:
            cell = doc.nodes[key]
            if (owner := cells.get(carried.get(key))) is not None:
                owner.data["rowspan"] += cell.data["rowspan"]
            else:
                cells[key] = replace(cell, data={**cell.data, "row": start + cell.data["row"]})
        start += table.data["shape"][0]
        table = doc.nodes.get(view.get("nextTable"))
    logical = replace(first, data={**first.data, "shape": (start, first.data["shape"][1])})
    return logical, list(cells.values())


def _joinable(left, right):
    if (left.kind != Kind.TEXT or right.kind != Kind.TEXT or
            any(line.data.get("method") != "native_text" or line.data.get("direction") != "ltr"
                or not line.text.strip() for line in (left, right)) or _NEW_ITEM.match(right.text)):
        return False
    x0, y0, x1, y1 = left.bbox
    a0, b0, a1, b1 = right.bbox
    height = min(y1 - y0, b1 - b0)
    if height <= 0 or max(y1 - y0, b1 - b0) > 1.5 * height:
        return False
    overlap = min(x1, a1) - max(x0, a0)
    aligned = min(abs(x0 - a0), abs(x1 - a1)) <= height
    indented_start = (height < x0 - a0 <= 2.4 * height and x1 - x0 >= .55 * left.source["width"]
                      and not left.text.endswith(("。", "！", "？", "；", ".", "!", "?")))
    if overlap < .72 * min(x1 - x0, a1 - a0) or not (aligned or indented_start):
        return False
    if left.source["page"] == right.source["page"]:
        if not -.15 * height <= b0 - y1 <= 1.1 * height:
            return False
        return not (left.text.endswith(("。", "！", "？", "；", ".", "!", "?"))
                    and x1 - x0 < .72 * (a1 - a0))
    return (right.source["page"] == left.source["page"] + 1
            and y1 >= .87 * left.source["height"] and b0 <= .23 * right.source["height"]
            and x1 - x0 >= .42 * left.source["width"]
            and not left.text.endswith(("。", "！", "？", "；", ".", "!", "?")))


def _join_text(left, right):
    adjacent_han = _HAN.fullmatch(left[-1]) or _HAN.fullmatch(right[0])
    return left + ("" if adjacent_han else " ") + right


def final_sections(doc, views, embedded_ids):
    """Group native PDF prose while respecting structural and page boundaries."""
    result = []
    previous = last_line = None
    for section in doc.sections:
        if section.kind == Kind.SHEET:
            previous = last_line = None
        blocks = []
        result.append((section, blocks))
        for key in section.data["reading_order"]:
            block = doc.nodes[key]
            if block.kind in {Kind.HEADER, Kind.FOOTER} or key in embedded_ids:
                continue
            if views.get(key, {}).get("previousTable"):
                previous = last_line = None
                continue
            items = [block]
            if block.data.get("method") == "native_text" and block.kind in {Kind.HEADING, Kind.TEXT}:
                if (parts := _NUMBERED_HEADING.match(block.text)) and not parts[2]:
                    items = [replace(block, kind=Kind.HEADING)]
                elif parts and block.kind == Kind.HEADING and len(parts[2]) >= 8:
                    items = [replace(block, text=parts[1]),
                             replace(block, id=block.id + "-body", kind=Kind.TEXT, text=parts[2])]
            for line in items:
                if last_line is not None and _joinable(last_line, line):
                    previous.text = _join_text(previous.text.rstrip(), line.text.lstrip())
                else:
                    previous = replace(line)
                    blocks.append(previous)
                last_line = line
    return result
