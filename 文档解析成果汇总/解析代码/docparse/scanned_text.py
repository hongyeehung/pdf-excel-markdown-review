"""Group neighboring OCR lines into scan paragraphs while retaining line provenance."""

import re


_LIST_START = re.compile(r"^(?:[•▪◦●◆◇✓✔►»><+*]|[)}\]]{1,2}>|[–—-]\s|(?:\d{1,3}|[A-Za-z])[.)、]\s|\[\d+\])")
_FIELD_START = re.compile(r"^[^:：]{1,32}[:：]")


def prose_line(text):
    if text.isupper() or _LIST_START.match(text) or _FIELD_START.match(text):
        return False
    if len(re.findall(r"[\u3400-\u9fff]", text)) >= 6:
        return True
    words = re.findall(r"[^\W\d_]+", text)
    if sum(map(len, words)) < 10:
        return False
    if len(words) <= 5 and sum(word[0].isupper() for word in words) >= .65 * len(words):
        return False
    return len(words) >= 3 or (len(words) == 2 and (text[0].islower() or text.endswith(".")))


def continuation_cost(paragraph, current, boundaries):
    previous = paragraph[-1]
    left, top, right, bottom = previous["bbox"]
    x, y, end, base = current["bbox"]
    first_height, second_height = bottom - top, base - y
    height = min(first_height, second_height)
    gap = y - bottom
    alignment = min(abs(left - x), abs(right - end))
    if (height <= 0 or max(first_height, second_height) > 1.5 * height
            or not -.15 * height <= gap <= 1.2 * height or alignment > .9 * height):
        return None
    overlap_left, overlap_right = max(left, x), min(right, end)
    shared = overlap_right - overlap_left
    if shared < .75 * min(right - left, end - x):
        return None
    if right - left < .55 * (end - x):
        return None
    last_line_short = right - left < .55 * (paragraph[0]["bbox"][2] - paragraph[0]["bbox"][0])
    if current["text"][0].isupper() and (last_line_short or previous["text"][-1].isdigit()):
        return None
    if previous["text"].endswith((".", "。", "!", "?", "！", "？")) and right - left < .72 * (end - x):
        return None
    for a, b, c, d in boundaries:
        horizontal = min(overlap_right, c) - max(overlap_left, a)
        if horizontal > .25 * shared and min(base, d) - max(top, b) > .5 * height:
            return None
    return abs(gap) + alignment


def scan_paragraphs(lines, boundaries):
    paragraphs = []
    prose_groups = []
    for line in sorted(lines, key=lambda item: (item["bbox"][1], item["bbox"][0])):
        if not prose_line(line["text"]):
            paragraphs.append([line])
            continue
        matches = [(cost, index) for index, paragraph in enumerate(prose_groups)
                   if (cost := continuation_cost(paragraph, line, boundaries)) is not None]
        if matches:
            _, best = min(matches)
            prose_groups[best].append(line)
        else:
            paragraph = [line]
            paragraphs.append(paragraph)
            prose_groups.append(paragraph)
    source_order = {id(line): index for index, line in enumerate(lines)}
    return sorted(paragraphs, key=lambda paragraph: min(source_order[id(line)] for line in paragraph))
