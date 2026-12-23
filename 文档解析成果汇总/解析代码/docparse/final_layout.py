"""Join PDF page fragments for the document-level Markdown export."""

from dataclasses import replace

from .model import Kind, Relation
from .native_text import NUMBERED_HEADING, can_join_lines, inline_heading, join_native_text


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
                if (parts := NUMBERED_HEADING.match(block.text)) and not parts[2]:
                    items = [replace(block, kind=Kind.HEADING)]
                elif block.kind == Kind.HEADING and (split := inline_heading(block.text)):
                    title, body = split
                    items = [replace(block, text=title),
                             replace(block, id=block.id + "-body", kind=Kind.TEXT, text=body)]
            for line in items:
                if last_line is not None and can_join_lines(last_line, line):
                    previous.text = join_native_text(previous.text.rstrip(), line.text.lstrip())
                else:
                    previous = replace(line)
                    blocks.append(previous)
                last_line = line
    return result
