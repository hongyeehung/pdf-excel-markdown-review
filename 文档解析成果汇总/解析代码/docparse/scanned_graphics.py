"""Separate large visual regions from text on flattened, illustrated scans."""

from io import BytesIO
from statistics import median

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def components(mask, join):
    """Connect nearby tiles, while measuring bounds and coverage on the original mask."""
    dilated = Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(join))
    remaining = {tuple(point) for point in np.argwhere(np.asarray(dilated))}
    while remaining:
        stack = [remaining.pop()]
        points = []
        while stack:
            row, col = stack.pop()
            if mask[row, col]:
                points.append((row, col))
            for neighbor in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1)):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    stack.append(neighbor)
        if points:
            y, x = zip(*points)
            yield len(points), (min(x), min(y), max(x) + 1, max(y) + 1)


def intersection_fraction(box, other):
    left, top, right, bottom = box
    x0, y0, x1, y1 = other
    shared_width = max(0, min(right, x1) - max(left, x0))
    shared_height = max(0, min(bottom, y1) - max(top, y0))
    area = (right - left) * (bottom - top)
    return shared_width * shared_height / area if area > 0 else 0


def line_bounds(line):
    x, y, right, bottom = zip(*(word["bbox"] for word in line))
    return min(x), min(y), max(right), max(bottom)


def line_confidence(line):
    return sum(word["confidence"] for word in line) / len(line)


def confident_text(lines):
    for line in lines:
        text = "".join(word["text"] for word in line)
        confidence = line_confidence(line)
        if ((confidence >= 76 and sum(char.isalnum() for char in text) >= 5)
                or (confidence >= 85 and sum(char.isdigit() for char in text) >= 3)):
            yield line_bounds(line), line


def split_at_caption(image, bounds, caption):
    """Split a merged figure when full-width whitespace isolates a text line."""
    left, top, right, bottom = bounds
    _, text_top, _, text_bottom = caption
    margin = text_bottom - text_top
    upper, lower = text_top - margin, text_bottom + margin
    if upper - top < margin or bottom - lower < margin:
        return (bounds,)
    for y0, y1 in ((upper, text_top), (text_bottom, lower)):
        pixels = np.asarray(image.crop((left, y0, right, y1)).convert("RGB"))
        if (pixels.min(axis=-1) >= 245).mean() < .97:
            return (bounds,)
    return (left, top, right, upper), (left, lower, right, bottom)


def exclude_text_regions(image, regions, evidence):
    """Keep text panels and captions between otherwise separate images."""
    for bounds, kind in regions:
        overlaps = [line for line, _ in evidence if intersection_fraction(line, bounds) > .55]
        if len(overlaps) > 1:
            continue
        if overlaps and kind != "square":
            for part in split_at_caption(image, bounds, overlaps[0]):
                yield part, kind
        else:
            yield bounds, kind


def retain_clear_text(lines, evidence, regions):
    """Sparse OCR can retain real labels that automatic block OCR skips."""
    occupied = [line_bounds(line) for line in lines]
    positions = {bounds: index for index, bounds in enumerate(occupied)}
    for bounds, line in evidence:
        if any(intersection_fraction(bounds, graphic) > .18 for graphic, _ in regions):
            continue
        if bounds in positions:
            index = positions[bounds]
            existing = lines[index]
            # If both passes read the same letters, use the stronger word segmentation.
            if ("".join(word["text"] for word in line) == "".join(word["text"] for word in existing)
                    and line_confidence(line) > line_confidence(existing)):
                lines[index] = line
            continue
        if any(intersection_fraction(bounds, other) > .48 for other in occupied):
            continue
        lines.append(line)
        occupied.append(bounds)
    return lines


def graphic_regions(image, *, dense_figures=False):
    """Find continuous photo texture, light diagram ink, and dense square patterns."""
    width, height = image.size
    scale = min(1, 1600 / max(width, height))
    tile = 12
    cols, rows = int(width * scale) // tile, int(height * scale) // tile
    if rows < 10 or cols < 10:
        return []
    pixels = image.convert("RGB").resize((cols * tile, rows * tile), Image.Resampling.BOX)
    rgb = np.asarray(pixels, dtype=np.float32).reshape(rows, tile, cols, tile, 3).transpose(0, 2, 1, 3, 4)
    gray = rgb.mean(axis=-1)
    chroma = rgb.max(axis=-1) - rgb.min(axis=-1)
    variation = gray.std(axis=(2, 3))

    def proportion(condition):
        return condition.mean(axis=(2, 3))

    def pixel_bounds(bounds, padding):
        left, top, right, bottom = bounds
        return (max(0, round((left - padding) * width / cols)),
                max(0, round((top - padding) * height / rows)),
                min(width, round((right + padding) * width / cols)),
                min(height, round((bottom + padding) * height / rows)))

    tiles = rows * cols
    if dense_figures:
        # Product renders and softly lit photos can have little saturated color.
        visible = (proportion(gray < 245) > .72) & (variation > 3)
        tone = (proportion(chroma > 19) > .12) | (proportion(gray < 215) > .28)
        dark = proportion(gray < 180) > .55
        mask = (visible & tone) | dark
        proposals = {}
        for join in (3, 1):
            for count, bounds in components(mask, join):
                left, top, right, bottom = bounds
                w, h = right - left, bottom - top
                if min(w, h) >= 4 and count >= max(.0028 * tiles, .37 * w * h) and w * h <= .55 * tiles:
                    proposals[pixel_bounds(bounds, .45)] = "illustration"
        return list(proposals.items())

    photo = (proportion(gray < 240) > .64) & (proportion(chroma > 21) > .40) & (variation > 6)
    diagram = (proportion((gray > 178) & (gray < 242) & (chroma < 15)) > .31) & (proportion(chroma > 20) < .20)
    square = ((proportion(gray < 95) > .16) & (proportion(gray > 225) > .14)
              & (proportion(chroma > 30) < .20) & (variation > 57))
    visual = []
    for kind, mask, join in (("photo", photo, 3), ("diagram", diagram, 11), ("square", square, 3)):
        for count, (left, top, right, bottom) in components(mask, join):
            w, h = right - left, bottom - top
            area = w * h
            density = count / area
            if area >= .75 * tiles or min(w, h) < 6:
                continue
            if kind == "photo" and (count < .018 * tiles or density < .53):
                continue
            if kind == "diagram" and (count < .018 * tiles or not .22 <= density <= .77):
                continue
            if kind == "square" and (count < max(28, .0015 * tiles) or density < .58 or not .72 <= w / h <= 1.38):
                continue
            bounds = (left, top, right, bottom)
            if any(intersection_fraction(bounds, existing) > .55 for existing, _ in visual):
                continue
            visual.append((bounds, kind))

    # These are weak visual cues on ordinary form pages. Require a substantial image region
    # before applying them to body OCR, and keep the table recovery path independent.
    if not any(kind != "square" and (b[2] - b[0]) * (b[3] - b[1]) >= .045 * tiles for b, kind in visual):
        return []
    return [(pixel_bounds(bounds, .65), kind) for bounds, kind in visual]


def mask_graphics(image, regions):
    masked = image.copy()
    draw = ImageDraw.Draw(masked)
    for bbox, _ in regions:
        draw.rectangle(bbox, fill="white")
    return masked


def supplemental_regions(image, protected, evidence):
    """Find independent images in the parts of a scan left outside tables and earlier figures."""
    accepted = []
    for bounds, kind in graphic_regions(mask_graphics(image, protected), dense_figures=True):
        if any(intersection_fraction(bounds, other) > .035 for other, _ in protected):
            continue
        if any(intersection_fraction(bounds, other) > .6 or intersection_fraction(other, bounds) > .6
               for other in accepted):
            continue
        left, top, right, bottom = bounds
        height = bottom - top
        trimmed_top, trimmed_bottom = top, bottom
        for box, _ in evidence:
            if intersection_fraction(box, bounds) <= .55 or box[2] - box[0] < (right - left) * .55:
                continue
            if box[1] - top < height * .25 and box[3] - top <= height * .30:
                trimmed_top = max(trimmed_top, box[3] + 1)
            if bottom - box[3] < height * .25 and bottom - box[1] <= height * .30:
                trimmed_bottom = min(trimmed_bottom, box[1] - 1)
        if trimmed_bottom - trimmed_top < height * .65:
            continue
        trimmed = (left, trimmed_top, right, trimmed_bottom)
        text = [box for box, _ in evidence if intersection_fraction(box, trimmed) > .55]
        if len(text) >= 2 or any(intersection_fraction(trimmed, box) > .16 for box in text):
            continue
        sample = image.crop(trimmed).convert("RGB")
        sample.thumbnail((96, 96))
        low, high = np.percentile(np.asarray(sample), (5, 95), axis=(0, 1))
        if max(high - low) < 16:
            continue
        accepted.append(trimmed)
        yield trimmed, kind


def graphic_assets(image, regions):
    for bbox, kind in regions:
        patch = image.crop(bbox)
        patch.thumbnail((1500, 1500), Image.Resampling.LANCZOS)
        payload = BytesIO()
        if kind in {"photo", "illustration"}:
            patch.convert("RGB").save(payload, "JPEG", quality=83, optimize=True)
        else:
            patch.save(payload, "PNG", optimize=True)
        yield bbox, kind, payload.getvalue(), ".jpg" if kind == "photo" else ".png"


def split_wide_lines(lines):
    """Keep far-apart words on the same baseline in separate text regions."""
    for words in lines:
        gap = max(16, 2.4 * median(word["bbox"][3] - word["bbox"][1] for word in words))
        current = []
        for word in sorted(words, key=lambda word: word["bbox"][0]):
            if current and word["bbox"][0] - current[-1]["bbox"][2] > gap:
                yield current
                current = []
            current.append(word)
        yield current
