"""Numbered headings and paragraph boundaries in native PDF text."""

from dataclasses import replace
import re

from .model import Kind


NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)+\s*[A-Za-z\u3400-\u9fff][^：:]{0,47}[：:])\s*(.*)$")
_NEW_ITEM = re.compile(r"^(?:[•▪◦●◆]|[（(]?\d+[）).、]|[^：:]{1,22}[：:])")
_HAN = re.compile(r"[\u3400-\u9fff]")
_STOP = ("。", "！", "？", "；", ".", "!", "?")


def inline_heading(text):
    match = NUMBERED_HEADING.match(text)
    return match.groups() if match and len(match[2]) >= 8 else None


def line_bounds(block, *, last=False):
    if lines := block.data.get("native_lines"):
        line = lines[-1 if last else 0]
        return line.get("physical_bbox", line["bbox"])
    return block.bbox


def can_join_lines(left, right):
    if (left.kind != Kind.TEXT or right.kind != Kind.TEXT or
            any(line.data.get("method") != "native_text" or line.data.get("direction") != "ltr"
                or not line.text.strip() for line in (left, right)) or _NEW_ITEM.match(right.text)):
        return False
    x0, y0, x1, y1 = line_bounds(left, last=True)
    a0, b0, a1, b1 = line_bounds(right)
    height = min(y1 - y0, b1 - b0)
    if height <= 0 or max(y1 - y0, b1 - b0) > 1.5 * height:
        return False
    overlap = min(x1, a1) - max(x0, a0)
    aligned = min(abs(x0 - a0), abs(x1 - a1)) <= height
    ended = left.text.endswith(_STOP)
    indented = height < x0 - a0 <= 2.4 * height and x1 - x0 >= .55 * left.source["width"] and not ended
    if overlap < .72 * min(x1 - x0, a1 - a0) or not (aligned or indented):
        return False
    if left.source["page"] == right.source["page"]:
        return -.15 * height <= b0 - y1 <= 1.1 * height and not (ended and x1 - x0 < .72 * (a1 - a0))
    return (right.source["page"] == left.source["page"] + 1
            and y1 >= .87 * left.source["height"] and b0 <= .23 * right.source["height"]
            and x1 - x0 >= .42 * left.source["width"] and not ended)


def join_native_text(left, right):
    adjacent_han = _HAN.fullmatch(left[-1]) or _HAN.fullmatch(right[0])
    return left + ("" if adjacent_han else " ") + right


def group_inline_heading_bodies(blocks):
    """Separate supported inline headings on the page and retain each source line."""
    result = []
    for block in blocks:
        if split := block.data.get("inline_heading_boxes"):
            title, body = inline_heading(block.text)
            title_box, body_box = split
            data = {key: value for key, value in block.data.items() if key != "inline_heading_boxes"}
            result.append(replace(block, text=title, source={**block.source, "bbox": title_box}, data=data))
            result.append(replace(block, id=f"{block.id}-body", kind=Kind.TEXT, text=body,
                                  source={**block.source, "bbox": body_box},
                                  data={**data, "native_lines": [
                                      {"text": body, "bbox": body_box, "physical_bbox": block.bbox}
                                  ]}))
            continue
        previous = result[-1] if result else None
        if previous is not None and previous.data.get("native_lines") and can_join_lines(previous, block):
            previous.text = join_native_text(previous.text.rstrip(), block.text.lstrip())
            previous.data["native_lines"].append({"text": block.text, "bbox": block.bbox})
            left, top, right, bottom = previous.bbox
            x0, y0, x1, y1 = block.bbox
            previous.source["bbox"] = (min(left, x0), min(top, y0), max(right, x1), max(bottom, y1))
        else:
            result.append(block)
    return result
