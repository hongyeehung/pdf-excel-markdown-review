"""Local OCR with word boxes, line grouping and engine-reported scores."""

from collections import defaultdict
import csv
from io import BytesIO, StringIO
import os
import shutil
import subprocess


def engine_available(languages):
    if not shutil.which("tesseract"):
        return False
    result = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                            text=True, timeout=15)
    return result.returncode == 0 and set(languages.split("+")) <= set(result.stdout.split())


def read_image(image, languages, mode):
    binary = BytesIO()
    image.save(binary, format="PNG")
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", languages, "--psm", str(mode), "tsv"],
        input=binary.getvalue(), capture_output=True, timeout=90,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    lines = defaultdict(list)
    for item in csv.DictReader(StringIO(result.stdout.decode("utf-8-sig")), delimiter="\t",
                               quoting=csv.QUOTE_NONE):
        word = (item.get("text") or "").strip()
        if item["level"] != "5" or not word:
            continue
        key = tuple(item[field] for field in ("block_num", "par_num", "line_num"))
        x, y, width, height = (int(item[field]) for field in ("left", "top", "width", "height"))
        lines[key].append({"text": word, "bbox": (x, y, x + width, y + height),
                           "confidence": float(item["conf"])})
    return list(lines.values())


def spreadsheet_figures(doc, languages, workers):
    """OCR each unique local raster asset once, even when it has multiple placements."""
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    from PIL import Image

    from .model import Kind

    if not engine_available(languages):
        doc.warn("ocr_engine_or_languages_unavailable", languages=languages)
        return
    figures = [item for item in doc.nodes.values() if item.kind == Kind.FIGURE and item.data.get("asset")]
    jobs = {}
    raster = {".png", ".jpeg", ".jpg", ".bmp", ".webp", ".tiff", ".tif", ".gif"}

    def process(path):
        with Image.open(path) as original:
            image = original.convert("RGB")
            if max(image.size) > 2000:
                scale = 2000 / max(image.size)
                image = image.resize(tuple(max(1, round(size * scale)) for size in image.size))
            lines = read_image(image, languages, 11)
            if not lines and min(image.size) < 160:
                scale = min(3, 2000 / max(image.size))
                enlarged = image.resize(tuple(max(1, round(size * scale)) for size in image.size))
                lines = read_image(enlarged, languages, 11)
            return [
                {"text": " ".join(word["text"] for word in line),
                 "ocr_score": round(sum(w["confidence"] for w in line) / len(line), 1)}
                for line in lines
            ]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for figure in figures:
            path = doc.media / Path(figure.data["asset"]).name
            if path.suffix.lower() not in raster:
                doc.warn("xlsx_figure_ocr_unsupported_media", block=figure.id, format=path.suffix)
            elif path not in jobs:
                jobs[path] = pool.submit(process, path)
        for figure in figures:
            path = doc.media / Path(figure.data["asset"]).name
            if path not in jobs:
                continue
            try:
                found = jobs[path].result()
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired, Image.DecompressionBombError) as exc:
                doc.warn("ocr_failed", block=figure.id, error=str(exc))
                continue
            figure.text = "\n".join(line["text"] for line in found)
            figure.data["ocr"] = found
            if not found or any(line["ocr_score"] < 65 for line in found):
                doc.warn("ocr_review", block=figure.id, lines=len(found),
                         below_65=sum(line["ocr_score"] < 65 for line in found))
