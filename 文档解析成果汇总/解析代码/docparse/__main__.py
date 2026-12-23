"""Extract documents, tables and audio into Markdown, JSON and local media."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .model import Document


AUDIO_FORMATS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac", ".aiff"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--ocr-languages", default="chi_sim+eng")
    parser.add_argument("--no-ocr", action="store_true")
    parser.add_argument("--ocr-workers", type=int, default=3)
    parser.add_argument("--encoding", help="Encoding override for text, Markdown and CSV")
    parser.add_argument("--csv-delimiter", help="CSV delimiter override, for example ';' or tab")
    parser.add_argument("--audio-model", default="small", help="Faster Whisper model name or local directory")
    parser.add_argument("--audio-language", help="Optional speech language override, such as zh or en")
    parser.add_argument("--audio-workers", type=int, default=4)
    parser.add_argument("--audio-profile", choices=["baseline", "bilingual"], default="bilingual")
    parser.add_argument("--diarization-models", type=Path, help="Local sherpa-onnx segmentation and embedding models")
    args = parser.parse_args()
    if min(args.ocr_workers, args.audio_workers) < 1:
        parser.error("worker counts require positive integers")
    if args.csv_delimiter is not None and len(args.csv_delimiter) != 1:
        parser.error("--csv-delimiter requires one character")
    doc = Document(args.input.name, args.output / "media")
    suffix = args.input.suffix.lower()
    started = time.perf_counter()
    try:
        with args.input.open("rb") as handle:
            prefix = handle.read(1024)
        if b"%PDF-" in prefix and not prefix.startswith(b"PK"):
            from .pdf import parse_pdf

            parse_pdf(args.input, doc, ocr=not args.no_ocr, languages=args.ocr_languages,
                      workers=args.ocr_workers)
        elif suffix in {".xlsx", ".xlsm"}:
            from .xlsx import parse_xlsx

            parse_xlsx(args.input, doc)
            if not args.no_ocr:
                from .ocr import spreadsheet_figures

                spreadsheet_figures(doc, args.ocr_languages, args.ocr_workers)
        elif suffix == ".docx":
            from .word import parse_word

            parse_word(args.input, doc)
        elif suffix in {".txt", ".md", ".markdown", ".csv"}:
            from .text_formats import parse_delimited, parse_markdown, parse_text

            if suffix == ".csv":
                parse_delimited(args.input, doc, encoding=args.encoding, delimiter=args.csv_delimiter)
            elif suffix == ".txt":
                parse_text(args.input, doc, encoding=args.encoding)
            else:
                parse_markdown(args.input, doc, encoding=args.encoding)
        elif suffix in AUDIO_FORMATS:
            from .audio import parse_audio

            parse_audio(args.input, doc, model=args.audio_model, language=args.audio_language,
                        workers=args.audio_workers, profile=args.audio_profile,
                        diarization_models=args.diarization_models)
        else:
            parser.error("expected a PDF, Excel, DOCX, TXT, Markdown, CSV, or supported audio input")
        doc.write(args.output)
    except (OSError, ImportError, LookupError, RuntimeError, ValueError, BadZipFile, ParseError) as exc:
        print(f"{args.input}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"source": args.input.name, "sections": len(doc.sections),
                      "nodes": Counter(node.kind for node in doc.nodes.values()),
                      "relations": Counter(edge["type"] for edge in doc.edges),
                      "warnings": len(doc.warnings),
                      "seconds": round(time.perf_counter() - started, 3)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
