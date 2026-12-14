"""Extract a PDF or XLSX into Markdown, a JSON graph and local media."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .model import Document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--ocr-languages", default="chi_sim+eng")
    parser.add_argument("--no-ocr", action="store_true")
    parser.add_argument("--ocr-workers", type=int, default=3)
    args = parser.parse_args()
    if args.ocr_workers < 1:
        parser.error("--ocr-workers requires a positive integer")
    doc = Document(args.input.name, args.output / "media")
    try:
        with args.input.open("rb") as handle:
            prefix = handle.read(1024)
        if b"%PDF-" in prefix and not prefix.startswith(b"PK"):
            from .pdf import parse_pdf

            parse_pdf(args.input, doc, ocr=not args.no_ocr, languages=args.ocr_languages,
                      workers=args.ocr_workers)
        elif args.input.suffix.lower() in {".xlsx", ".xlsm"}:
            from .xlsx import parse_xlsx

            parse_xlsx(args.input, doc)
            if not args.no_ocr:
                from .ocr import spreadsheet_figures

                spreadsheet_figures(doc, args.ocr_languages, args.ocr_workers)
        else:
            parser.error("expected a PDF, XLSX, or XLSM")
        doc.write(args.output)
    except (OSError, ImportError, ValueError, BadZipFile, ParseError) as exc:
        print(f"{args.input}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"source": args.input.name, "sections": len(doc.sections),
                      "nodes": Counter(node.kind for node in doc.nodes.values()),
                      "relations": Counter(edge["type"] for edge in doc.edges),
                      "warnings": len(doc.warnings)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
