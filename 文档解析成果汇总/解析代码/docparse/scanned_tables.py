"""Recover tables from raster pages using pixel rules and OCR word geometry."""

from collections import defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from math import ceil
from statistics import median
import re
import subprocess

import numpy as np
from PIL import Image, ImageOps

from .ocr import engine_available, read_image


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    colspan: int
    bbox: tuple
    text: str
    scores: tuple
    method: str
    page_ocr_text: str
    before_retry: str | None = None


@dataclass
class Grid:
    x: tuple
    y: tuple
    cells: list
    method: str = "raster_rules_and_crop_ocr"

    @property
    def bbox(self):
        return self.x[0], self.y[0], self.x[-1], self.y[-1]


def runs(mask):
    changes = np.flatnonzero(np.diff(mask, prepend=False, append=False))
    return zip(changes[::2].tolist(), changes[1::2].tolist())


def clustered_positions(positions, tolerance):
    groups = []
    for position in sorted(positions):
        if not groups or position - groups[-1][-1] > tolerance:
            groups.append([])
        groups[-1].append(position)
    return groups


def horizontal_grids(pixels):
    height, width = pixels.shape
    min_run = round(width * 0.17)
    endpoint_slack = max(4, round(width * 0.005))
    bridge = max(3, round(width * 0.003))
    lines_by_extent = []
    for y, row in enumerate(pixels):
        segments = []
        for start, end in runs(row < 246):
            if segments and start - segments[-1][1] <= bridge:
                segments[-1] = segments[-1][0], end
            else:
                segments.append((start, end))
        for left, right in segments:
            if right - left < min_run:
                continue
            index = next((i for i, (x0, x1, _) in enumerate(lines_by_extent)
                          if abs(x0 - left) <= endpoint_slack and abs(x1 - right) <= endpoint_slack), None)
            if index is None:
                lines_by_extent.append((left, right, [y]))
            else:
                lines_by_extent[index][2].append(y)
    for left, right, positions in lines_by_extent:
        lines = [round(median(group)) for group in clustered_positions(positions, max(2, round(height * 0.002)))
                 if group[-1] - group[0] <= max(4, height * 0.005)]
        if len(lines) < 4:
            continue
        min_gap = max(8, height * 0.007)
        differences = [b - a for a, b in zip(lines, lines[1:]) if min_gap < b - a < height * 0.045]
        if not differences:
            # A compact four-row table can occupy a large portion of a short page.
            gaps = [b - a for a, b in zip(lines, lines[1:])]
            regular = next((run for run in zip(gaps, gaps[1:], gaps[2:])
                            if min_gap < min(run) <= max(run) <= height * 0.12
                            and max(run) <= min(run) * 1.35), None)
            if regular is None:
                continue
            differences = regular
        max_gap = min(height * 0.10, median(differences) * 3.4)
        bands = [[lines[0]]]
        for y in lines[1:]:
            gap = y - bands[-1][-1]
            if gap < min_gap:
                continue
            if gap > max_gap:
                bands.append([])
            bands[-1].append(y)
        for band in bands:
            if len(band) >= 4:
                yield left, right, tuple(band)


def vertical_evidence(pixels, left, right, rows):
    """Detect vertical strokes and sustained colour transitions within each row."""
    result = []
    width = right - left
    step = max(2, round(pixels.shape[1] / 1100))
    inset = max(5, round(width * 0.018))
    for y0, y1 in zip(rows, rows[1:]):
        y_margin = 2
        band = pixels[y0 + y_margin:y1 - y_margin, left:right].astype(np.int16)
        near_left, center, near_right = band[:, :-2 * step], band[:, step:-step], band[:, 2 * step:]
        stroke = (near_left - center > 9) & (near_right - center > 9)
        transition = np.abs(near_left - near_right) > 11
        observed = stroke | transition
        y = np.arange(band.shape[0])[:, None]
        last_gap = np.maximum.accumulate(np.where(observed, -1, y), axis=0)
        continuity = np.max(y - last_gap, axis=0) / band.shape[0]
        coverage = np.mean(observed, axis=0)
        candidates = {}
        for a, b in runs((continuity >= 0.71) | (coverage >= 0.57)):
            if b - a > 5 * step:
                continue
            index = a + int((continuity[a:b] + coverage[a:b]).argmax())
            local = index + step
            if inset < local < width - inset:
                candidates[left + local] = bool(np.max(continuity[a:b]) >= 0.71)
        result.append(candidates)
    return result


def text_words(lines):
    return [(line, word) for line, words in enumerate(lines, 1) for word in words]


def center(bbox):
    return (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2


def cell_text(items):
    by_line = defaultdict(list)
    for line, word in items:
        by_line[line].append(word)
    ordered = sorted(by_line.values(), key=lambda words: min(word["bbox"][1] for word in words))
    lines = []
    for words in ordered:
        top = min(word["bbox"][1] for word in words)
        bottom = max(word["bbox"][3] for word in words)
        if lines:
            previous_top, previous_bottom, previous_words = lines[-1]
            overlap = min(previous_bottom, bottom) - max(previous_top, top)
            if overlap >= 0.6 * min(previous_bottom - previous_top, bottom - top):
                previous_words.extend(words)
                continue
        lines.append((top, bottom, words))
    return "\n".join(" ".join(word["text"] for word in sorted(words, key=lambda w: w["bbox"][0]))
                     for _, _, words in lines)


def text_column_boundaries(rows, left, right):
    """Use repeated whitespace gaps to separate cells within ruled rows."""
    width = right - left
    groups = []
    for items in rows:
        words = sorted((word for _, word in items), key=lambda word: word["bbox"][0])
        groups.append([(a["bbox"][2], b["bbox"][0]) for a, b in zip(words, words[1:])
                       if b["bbox"][0] - a["bbox"][2] >= width * 0.095])
    label_gaps = [gaps[0] for gaps in groups if gaps]
    if len(label_gaps) < max(3, len(rows) * 0.65):
        return [], []

    def aligned(gaps, required):
        if len(gaps) < required:
            return None
        midpoint = round((median(gap[0] for gap in gaps) + median(gap[1] for gap in gaps)) / 2)
        if sum(a < midpoint < b for a, b in gaps) >= required:
            return midpoint
        return None

    first = aligned(label_gaps, max(3, ceil(len(rows) * 0.6)))
    if first is None:
        return [], []
    last_gaps = [gaps[1] for gaps in groups if len(gaps) == 2]
    second = aligned(last_gaps, 4)
    if second is None or second - first < width * 0.17:
        second = None
    candidates = [x for x in (first, second) if x is not None]
    return candidates, [
        {x: True for index, x in enumerate(candidates)
         if len(gaps) > index and gaps[index][0] < x < gaps[index][1]}
        for gaps in groups
    ]


def crop_words(pixels, bbox, languages):
    left, top, right, bottom = bbox
    crop = pixels[top:bottom, left:right]
    # Whiten light rules and shading while retaining antialiased dark text.
    foreground = np.minimum(crop.astype(np.uint16) * 6 // 5, 255)
    cleaned = Image.fromarray(np.where(crop >= 183, 255, foreground).astype(np.uint8))
    lines = read_image(cleaned, languages, 11)
    for line in lines:
        for word in line:
            x0, y0, x1, y1 = word["bbox"]
            word["bbox"] = x0 + left, y0 + top, x1 + left, y1 + top
    return lines


def ink_crop(pixels, bbox):
    left, top, right, bottom = bbox
    gray = pixels[top + 3:bottom - 3, left + 3:right - 3]
    dark = gray < 153
    rows, cols = np.where(dark)
    if len(rows) < 8:
        return None
    return gray[rows.min():rows.max() + 1, cols.min():cols.max() + 1]


def single_line(pixels, languages):
    image = ImageOps.autocontrast(Image.fromarray(pixels))
    if image.height < 48:
        scale = min(3, 48 / max(image.height, 1))
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.BICUBIC)
    image = ImageOps.expand(image, border=16, fill=255)
    try:
        words = [word for line in read_image(image, languages, 7) for word in line]
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return "", ()
    return " ".join(w["text"] for w in words), tuple(w["confidence"] for w in words)


def stacked_bar(mask):
    """Detect a separated baseline bar beneath a sign using its actual ink."""
    bands = list(runs(mask.any(axis=1)))
    if len(bands) != 2:
        return False
    (top, upper), (lower, bottom) = bands
    return (upper - top >= mask.shape[0] * .42 and lower - upper >= 1
            and bottom - lower <= mask.shape[0] * .28
            and int(mask[lower:bottom].sum(axis=1).max()) >= mask.shape[1] * .78)


@lru_cache(maxsize=1)
def greek_ocr_available():
    try:
        return engine_available("ell")
    except (OSError, subprocess.TimeoutExpired):
        return False


def refine_cell(pixels, cell, label, languages, *, borderless):
    """Use tight, single-line crops only for ambiguous fields, retaining original evidence."""
    old = cell.text
    compact = "".join(old.split())
    code = bool(re.fullmatch(r"\$[A-Z]\d{3,}[A-Z\d-]*", compact))
    malformed = bool(re.fullmatch(r"\d+\.\d+\.\d+(?:mV|V|mA|A)", compact))
    sign = compact.startswith(("<", ">")) or bool(re.search(r"\d[A-Za-z]*\+\d", compact))
    unknown_suffix = bool(re.fullmatch(r"[a-zA-Z/]{1,8}\?", compact))
    ohms = bool(re.search(r"(?:resistance|impedance|阻抗|电阻)", label, re.IGNORECASE)
                and re.fullmatch(r"(?:[<>]=?|[≤≥])?\d+(?:\.\d+)?[mkM]?Q", compact))
    empty = not compact and borderless
    if not any((code, malformed, sign, unknown_suffix, ohms, empty)):
        return cell
    crop = ink_crop(pixels, cell.bbox)
    if crop is None or crop.shape[0] <= 4:
        return cell

    text, scores = old, cell.scores
    if code or malformed or empty:
        candidate, confidence = single_line(crop, languages)
        candidate_compact = "".join(candidate.split())
        if confidence and (
            (empty and min(confidence) >= 75 and len(candidate) <= 10)
            or (code and candidate_compact == "S" + compact[1:] and min(confidence) >= 55)
            or (malformed and re.fullmatch(r"\d+\.\d+[+]\d+\.\d+(?:mV|V|mA|A)", candidate_compact)
                and min(confidence) >= 50)
        ):
            text, scores = candidate, confidence

    compact = "".join(text.split())
    mask = crop < 153
    glyphs = [mask[:, a:b] for a, b in runs(mask.any(axis=0))]
    ascii_inequality = compact.startswith(("<=", ">="))
    if (len(glyphs) == len(compact) - int(ascii_inequality)
            and compact.startswith(("<", ">")) and stacked_bar(glyphs[0])):
        prefix = "≤" if compact[0] == "<" else "≥"
        text = re.sub(r"^[<>](?:\s*=)?", prefix, text, count=1)
    elif len(glyphs) == len(compact) and re.search(r"\d[A-Za-z]*\+\d", compact):
        if compact.count("+") == 1 and stacked_bar(glyphs[compact.index("+")]):
            text = text.replace("+", "±", 1)

    if unknown_suffix and len(glyphs) == len(compact):
        superscript = glyphs[-1]
        ink_rows = np.flatnonzero(superscript.any(axis=1))
        if ink_rows.size and ink_rows[-1] < crop.shape[0] * .75:
            candidate, _ = single_line(np.where(superscript[ink_rows[0]:ink_rows[-1] + 1], 0, 255)
                                       .astype(np.uint8), languages)
            if candidate in ("2", "3"):
                text = text[:-1] + candidate.translate(str.maketrans("23", "²³"))
    if ohms and len(glyphs) == len(compact) - int(ascii_inequality) and greek_ocr_available():
        candidate, _ = single_line(np.where(glyphs[-1], 0, 255).astype(np.uint8), "ell")
        if candidate == "Ω":
            text = text[:-1] + candidate

    if text == old:
        return cell
    return replace(cell, text=text, scores=scores, method="cell_crop_ocr", before_retry=old)


def refine_grid(pixels, grid, languages):
    labels = {cell.row: cell.text for cell in grid.cells if cell.col == 0}
    grid.cells = [refine_cell(pixels, cell, labels.get(cell.row, ""), languages,
                              borderless=grid.method == "raster_aligned_text")
                  if cell.col > 0 else cell for cell in grid.cells]
    return grid


def rows_by_center(lines, left, right, y):
    rows = [[] for _ in y[1:]]
    for line, word in text_words(lines):
        x, cy = center(word["bbox"])
        if left <= x < right and y[0] <= cy < y[-1]:
            row = int(np.searchsorted(y, cy, side="right")) - 1
            rows[row].append((line, word))
    return rows


def row_groups(words, glyph):
    ordered = sorted(words, key=lambda word: center(word["bbox"])[1])
    baselines = []
    for word in ordered:
        cy = center(word["bbox"])[1]
        if not baselines or cy - baselines[-1][0] > glyph * 0.65:
            baselines.append((cy, []))
        baselines[-1][1].append(word)
    for _, row in baselines:
        groups = []
        for word in sorted(row, key=lambda word: word["bbox"][0]):
            if not groups or word["bbox"][0] - groups[-1][-1]["bbox"][2] > glyph * 2.7:
                groups.append([])
            groups[-1].append(word)
        yield median(center(word["bbox"])[1] for word in row), groups


def borderless_grids(pixels, lines, ruled):
    """Accept repeated label/value/unit columns only when the alignment supports a grid."""
    height, width = pixels.shape
    words = [word for _, word in text_words(lines) if not any(
        grid.x[0] <= center(word["bbox"])[0] <= grid.x[-1]
        and grid.y[0] <= center(word["bbox"])[1] <= grid.y[-1] for grid in ruled
    )]
    if not words:
        return
    glyph = max(4, median(w["bbox"][3] - w["bbox"][1] for w in words))
    rows = list(row_groups(words, glyph))
    numeric = re.compile(r"^(?:[<>≤≥=~≈±+−-]\s*)?\d[\d.,]*(?:\s*[%°a-zA-ZΩ]+)?$")
    consumed = set()
    for start, (_, first) in enumerate(rows):
        if start in consumed or len(first) != 3:
            continue
        lefts = [group[0]["bbox"][0] for group in first]
        if min(np.diff(lefts)) < glyph * 4:
            continue
        candidate = []
        for index in range(start, len(rows)):
            cy, groups = rows[index]
            if index in consumed or (candidate and cy - candidate[-1][1] > glyph * 6):
                break
            aligned = [[word for group in groups if abs(group[0]["bbox"][0] - x) <= glyph * 0.8
                        for word in group] for x in lefts]
            if not all(aligned[:2]) or sum(bool(group) for group in aligned) != len(groups):
                break
            candidate.append((index, cy, aligned))
        if len(candidate) < 4 or sum(bool(groups[-1]) for _, _, groups in candidate) < len(candidate) * .75:
            continue
        gaps = [b[1] - a[1] for a, b in zip(candidate, candidate[1:])]
        if max(gaps) > min(gaps) * 1.6:
            continue
        values = [cell_text([(0, w) for w in groups[1]]) for _, _, groups in candidate]
        if sum(bool(numeric.fullmatch(value)) for value in values) < max(3, len(candidate) - 1):
            continue
        pitch = median(gaps)
        headings = rows[start - 1][1] if start else ()
        title = None
        if start and start - 1 not in consumed and len(headings) == 1:
            header = headings[0]
            if (abs(header[0]["bbox"][0] - lefts[0]) <= glyph * .8
                    and header[-1]["bbox"][2] < lefts[1]
                    and .7 * pitch <= candidate[0][1] - rows[start - 1][0] <= 1.4 * pitch
                    and not header[-1]["text"].endswith((".", "。"))):
                title = header
        edge = round(glyph * .55)
        right = max(w["bbox"][2] for _, _, groups in candidate for group in groups for w in group)
        x = (max(0, lefts[0] - edge), lefts[1] - edge, lefts[2] - edge, min(width, right + edge))
        centers = ([rows[start - 1][0]] if title else []) + [cy for _, cy, _ in candidate]
        y = (max(0, round(centers[0] - pitch / 2)),
             *(round((a + b) / 2) for a, b in zip(centers, centers[1:])),
             min(height, round(centers[-1] + pitch / 2)))
        cells = []
        if title:
            text = cell_text([(0, w) for w in title])
            cells.append(Cell(0, 0, 3, (x[0], y[0], x[-1], y[1]), text,
                              tuple(w["confidence"] for w in title), "page_ocr", text))
        for row, (_, _, groups) in enumerate(candidate, int(bool(title))):
            for col, group in enumerate(groups):
                rect = (x[col], y[row], x[col + 1], y[row + 1])
                text = cell_text([(0, w) for w in group])
                cells.append(Cell(row, col, 1, rect, text, tuple(w["confidence"] for w in group),
                                  "page_ocr", text))
        consumed.update(index for index, _, _ in candidate)
        if title:
            consumed.add(start - 1)
        yield Grid(x, y, cells, "raster_aligned_text")


def recover_grids(image, lines, languages):
    pixels = np.asarray(image.convert("L"))
    recovered = []
    for left, right, y in horizontal_grids(pixels):
        page_rows = rows_by_center(lines, left, right, y)
        if sum(bool(items) for items in page_rows) < max(2, ceil(len(page_rows) * 0.33)):
            continue
        regional = crop_words(pixels, (left, y[0], right, y[-1]), languages)
        rows = rows_by_center(regional, left, right, y)
        vertical = vertical_evidence(pixels, left, right, y)
        slack = max(5, round(pixels.shape[1] / 430))
        hypotheses = clustered_positions([x for row in vertical for x in row], slack)
        stable = []
        for group in hypotheses:
            candidate = round(median(group))
            support = [i for i, row in enumerate(vertical) if any(abs(x - candidate) <= slack for x in row)]
            strong = sum(any(abs(x - candidate) <= slack and certain for x, certain in vertical[i].items())
                         for i in support)
            crossed = sum(any(word["bbox"][0] + slack < candidate < word["bbox"][2] - slack
                              for _, word in rows[i]) for i in support)
            if (strong >= 2 or len(support) >= max(3, ceil(len(rows) * 0.55))) and crossed * 3 < len(support):
                stable.append(candidate)
        inferred, inferred_rows = text_column_boundaries(rows, left, right)
        if not stable:
            stable, vertical = inferred, inferred_rows
        elif (inferred and inferred[0] < stable[0] - (right - left) * 0.07
              and sum(any(inferred[0] < center(word["bbox"])[0] < stable[0] for _, word in row)
                      for row in rows) >= 2):
            # A sparsely ruled label column can have only whitespace on its right.
            label = inferred[0]
            if len(inferred) == 2 and len(stable) <= 2:
                matching = min(stable, key=lambda x: abs(x - inferred[1]))
                if abs(matching - inferred[1]) < (right - left) * 0.07:
                    for signals, spaces in zip(vertical, inferred_rows):
                        if inferred[1] in spaces:
                            signals[matching] = True
            for signals, spaces in zip(vertical, inferred_rows):
                if label in spaces:
                    signals[label] = True
            stable.insert(0, label)
        if not stable:
            continue
        columns = (left, *stable, right)
        cells = []
        dual, labels = 0, 0
        for row, items in enumerate(rows):
            local = [0] + [i for i, x in enumerate(stable, 1)
                           if any(abs(x - v) <= slack for v in vertical[row])] + [len(columns) - 1]
            populated = 0
            for col, end in zip(local, local[1:]):
                bbox = columns[col], y[row], columns[end], y[row + 1]
                here = [(line, word) for line, word in items if bbox[0] <= center(word["bbox"])[0] < bbox[2]]
                page_here = [(line, word) for line, word in page_rows[row]
                             if bbox[0] <= center(word["bbox"])[0] < bbox[2]]
                page_text = cell_text(page_here)
                fallback = not here and bool(page_here)
                selected = page_here if fallback else here
                text = cell_text(selected)
                scores = tuple(item["confidence"] for _, item in selected)
                cells.append(Cell(row, col, end - col, bbox, text, scores,
                                  "page_ocr" if fallback else "table_crop_ocr", page_text))
                populated += bool(text)
                if col == 0 and re.search(r"[^\W\d_]{3}", text, flags=re.UNICODE):
                    labels += 1
            dual += populated >= 2
        if dual < max(3, len(rows) * 0.4) or labels < max(2, len(rows) * 0.56):
            continue
        recovered.append(Grid(columns, y, cells))
    grids = []
    for grid in sorted(recovered, key=lambda g: (-len(g.y), g.y[0], g.x[0])):
        x0, y0, x1, y1 = grid.bbox
        if any(max(x0, g.x[0]) < min(x1, g.x[-1]) and max(y0, g.y[0]) < min(y1, g.y[-1])
               for g in grids):
            continue
        grids.append(grid)
    grids.extend(borderless_grids(pixels, lines, grids))
    return [refine_grid(pixels, grid, languages) for grid in sorted(grids, key=lambda g: (g.y[0], g.x[0]))]
