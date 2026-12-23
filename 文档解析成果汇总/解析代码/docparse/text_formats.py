"""Text, Markdown and delimited records with physical line locators."""

import codecs
from collections import Counter
import csv
import io
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata
from urllib.parse import unquote

from .model import Block, Kind

LINE_END = re.compile(r"\r\n|\n|\r")
HEADING = re.compile(r"^(?:[一二三四五六七八九十]+[、.]|附录[：:]|[IVX]+\.\s+\S)")
MD_PUNCTUATION = re.compile(r"([\\`*_{\[\]}>#+!|])")


def literal(text):
    return MD_PUNCTUATION.sub(r"\\\1", text).replace("&", "&amp;").replace("<", "&lt;")


def read_text(path, doc, encoding):
    raw = path.read_bytes()
    if encoding:
        return raw.decode(encoding), encoding
    for bom, codec in [(codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
                       (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"),
                       (codecs.BOM_UTF8, "utf-8-sig")]:
        if raw.startswith(bom):
            return raw.decode(codec), codec
    if b"\0" in raw:
        raise ValueError("binary or BOM-less wide text; specify --encoding for wide text")
    for codec in ("utf-8", "gb18030", "cp1252"):
        try:
            text = raw.decode(codec)
        except UnicodeDecodeError:
            continue
        if codec != "utf-8":
            doc.warn("encoding_inferred", encoding=codec)
        return text, codec
    raise ValueError("text encoding could not be detected; specify --encoding")


def text_source(lines):
    return {"lines": list(lines)}


def text_fence(text):
    fence = "`" * max(3, 1 + max((len(run) for run in re.findall(r"`+", text)), default=0))
    return f"{fence}text\n{text}\n{fence}"


def classify_lines(lines):
    first = lines[0]
    if len(lines) == 1 and HEADING.match(first):
        return "heading"
    separator = bool(re.fullmatch(r"\s*[-=]{3,}\s*", first))
    if not separator and all(re.fullmatch(r"\S[^\t]*\t.+", line) for line in lines):
        return "field_group"
    if separator or any(line.startswith(("\t", "    ")) for line in lines):
        return "verbatim"
    if all(re.search(r"\S\s{2,}\S", line) or re.match(r"^\[\d+:\d+\]", line) for line in lines):
        return "verbatim"
    return "paragraph"


def paragraph_text(lines):
    value = lines[0]
    for next_line in lines[1:]:
        if not re.search(r"[\u3000-\u9fff，。；！、）]$", value):
            value += " "
        value += next_line.lstrip()
    return value


def parse_text(path, doc, *, encoding=None):
    text, codec = read_text(path, doc, encoding)
    lines = LINE_END.split(text)
    if lines[-1:] == [""]:
        lines.pop()
    doc.metadata.update(format="TXT", encoding=codec, physical_lines=len(lines))
    section = doc.add(Block("text", Kind.DOCUMENT, {"file": path.name}, path.stem))
    groups = []
    start = None
    for index, line in enumerate([*lines, ""], 1):
        page_break = line == "\f"
        if not line.strip() or page_break or HEADING.match(line):
            if start is not None:
                groups.append((start, index - 1, None))
                start = None
            if page_break or HEADING.match(line):
                groups.append((index, index, "break" if page_break else "heading"))
        elif start is None:
            start = index
    blocks = []
    for first, last, category in groups:
        chunk = lines[first - 1:last]
        raw = "\n".join(chunk)
        category = category or classify_lines(chunk)
        if first == last == 1 and len(raw) < 90 and len(groups) > 2 and category == "paragraph":
            category = "heading"
        kind = {"heading": Kind.HEADING, "break": Kind.BREAK, "paragraph": Kind.TEXT}.get(category, Kind.CODE)
        rendered = {
            Kind.HEADING: "## " + literal(raw),
            Kind.BREAK: "---",
            Kind.CODE: text_fence(raw),
            Kind.TEXT: literal(paragraph_text(chunk)),
        }[kind]
        blocks.append(doc.add(Block(f"lines-{first}-{last}", kind, text_source((first, last)), raw,
                                    {"role": category, "markdown": rendered}), section))
    doc.order(section, blocks)


def csv_records(text, delimiter):
    stream = io.StringIO(text, newline="")
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    records = []
    first = 1
    for row in reader:
        records.append((row, first, reader.line_num))
        first = reader.line_num + 1
    return records


def csv_delimiter(text):
    # Complete logical rows are more reliable evidence than counting characters
    # on physical lines, especially when a quoted field contains a delimiter.
    candidates = []
    for delimiter in (",", ";", "\t", "|"):
        try:
            records = csv_records(text, delimiter)
        except csv.Error:
            continue
        widths = [len(row) for row, _, _ in records if row]
        if widths and max(widths) > 1:
            counts = Counter(width for width in widths if width > 1)
            width = max(counts, key=lambda n: (counts[n], n))
            candidates.append(((counts[width] / len(widths), counts[width], width), delimiter))
    return max(candidates, key=lambda item: item[0])[1] if candidates else ","


def parse_delimited(path, doc, *, encoding=None, delimiter=None):
    text, codec = read_text(path, doc, encoding)
    delimiter = delimiter or csv_delimiter(text)
    try:
        records = csv_records(text, delimiter)
    except csv.Error as exc:
        raise ValueError(f"invalid CSV: {exc}") from exc
    doc.metadata.update(format="CSV", encoding=codec, delimiter=delimiter)
    root = doc.add(Block("csv", Kind.DOCUMENT, {"file": path.name}, path.stem))
    width = max((len(row) for row, _, _ in records), default=0)
    if not records:
        doc.order(root, [])
        return
    if len({len(row) for row, _, _ in records}) > 1:
        doc.warn("ragged_records", widths=sorted({len(row) for row, _, _ in records}))
    table = doc.add(Block("records", Kind.TABLE, {"lines": [1, records[-1][2]]}, data={
        "shape": [len(records), width], "cells": [], "positional": True,
        "header_rows": 1, "header_inferred": True,
        "records": [{"row": index, "lines": [first, last], "width": len(row)}
                    for index, (row, first, last) in enumerate(records, 1)]
    }), root)
    for index, (row, first, last) in enumerate(records):
        for col, value in enumerate(row):
            source = {"lines": [first, last], "record": index + 1, "column": col + 1}
            cell = doc.add(Block(f"r{index + 1}c{col + 1}", Kind.CELL, source, value, {
                "row": index, "col": col, "rowspan": 1, "colspan": 1,
                "preserve_whitespace": value != value.strip() or "  " in value or "\t" in value,
            }), table)
            table.data["cells"].append(cell.id)
    doc.order(root, [table])


def markdown_parser():
    from markdown_it import MarkdownIt
    from mdit_py_plugins.footnote import footnote_plugin
    from mdit_py_plugins.front_matter import front_matter_plugin
    from mdit_py_plugins.tasklists import tasklists_plugin

    return (MarkdownIt("commonmark").enable(["table", "strikethrough"])
            .use(front_matter_plugin).use(footnote_plugin).use(tasklists_plugin))


def structure_token(token):
    value = {"type": token.type}
    for key in ("tag", "attrs", "content", "info", "markup", "map", "meta"):
        data = getattr(token, key)
        if data:
            value[key] = data
    if token.children:
        value["children"] = [structure_token(child) for child in token.children]
    return value


def markdown_category(token, raw):
    name = token.type.removesuffix("_open")
    if name == "paragraph" and re.fullmatch(r"!?\[[^]]+\](?:\[[^]]*\]|\(.*\))", raw):
        return "image" if raw.startswith("!") else "paragraph"
    if name == "blockquote" and re.match(r"^>\s*\[![A-Z]+\]", raw):
        return "alert"
    if name == "paragraph" and re.fullmatch(r"\{%.*%\}", raw):
        return "template_token"
    if name == "html_block":
        if re.match(r"\s*<table\b", raw, re.I):
            return "html_table"
        if re.match(r"\s*<details\b", raw, re.I):
            return "html_distribution_note"
    return {"front_matter": "front_matter", "fence": "code", "code_block": "code",
            "ordered_list": "list", "bullet_list": "list", "table": "gfm_table"}.get(name, name)


def table_grid(tokens, first):
    rows = []
    for token in tokens[first + 1:]:
        if token.type == "table_close":
            break
        if token.type == "tr_open":
            rows.append([])
        if token.type == "inline" and rows:
            rows[-1].append("".join(item.content for item in token.children or []
                                    if item.type in {"text", "code_inline"}))
    return rows


def heading_slug(inline):
    words = "".join(token.content for token in inline.children or [] if token.type in {"text", "code_inline"})
    return "".join("-" if c.isspace() else c for c in words.lower().strip()
                   if c in "-_" or c.isspace() or unicodedata.category(c)[0] in "LMN")


def parse_markdown(path, doc, *, encoding=None):
    import yaml

    text, codec = read_text(path, doc, encoding)
    lines = LINE_END.split(text)
    env = {}
    tokens = markdown_parser().parse(text, env)
    metadata = {"format": "MD", "encoding": codec, "physical_lines": len(lines) - int(lines[-1] == ""),
                "references": [{"label": label, "target": unquote(item["href"])}
                               for label, item in env.get("references", {}).items()]}
    root = doc.add(Block("md", Kind.DOCUMENT, {"file": path.name}, path.stem))
    doc.metadata.update(metadata)
    kinds = {"heading": Kind.HEADING, "list": Kind.LIST, "list_item": Kind.LIST_ITEM,
             "blockquote": Kind.QUOTE, "alert": Kind.QUOTE, "code": Kind.CODE, "image": Kind.FIGURE,
             "paragraph": Kind.TEXT, "front_matter": Kind.METADATA}
    blocks = []
    front_end = 0
    stack = []
    protected = []
    slugs = set()
    for index, token in enumerate(tokens):
        if token.nesting == -1:
            if stack and stack[-1][0] == token.type.removesuffix("_close"):
                stack.pop()
            continue
        if token.type == "inline" or not token.map:
            continue
        start, end = token.map
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        raw = "\n".join(lines[start:end])
        mapped = markdown_category(token, raw)
        data = {"role": mapped, "token": structure_token(token), "depth": len(stack)}
        if index + 1 < len(tokens) and tokens[index + 1].type == "inline":
            data["inline"] = structure_token(tokens[index + 1])
            if mapped == "heading":
                base = heading_slug(tokens[index + 1])
                counter, slug = 0, base
                while slug in slugs:
                    counter += 1
                    slug = f"{base}-{counter}"
                slugs.add(slug)
                data["anchor"] = slug
        if mapped == "gfm_table":
            data["grid"] = table_grid(tokens, index)
        if mapped == "front_matter":
            front_end = end
            raw_yaml = "\n".join(lines[start + 1:end - 1]) + "\n"
            try:
                value = yaml.safe_load(raw_yaml)
                doc.metadata["front_matter"] = (json.loads(json.dumps(value, default=str))
                                                 if isinstance(value, dict) else raw_yaml)
            except (yaml.YAMLError, TypeError, ValueError):
                doc.warn("invalid_front_matter", lines=[start + 1, end])
                doc.metadata["front_matter"] = raw_yaml
        if mapped in {"code", "html_block", "html_table", "html_distribution_note", "front_matter"}:
            protected.append((start, end))
        parent = next((item[1] for item in reversed(stack) if item[1].kind in
                       {Kind.LIST, Kind.LIST_ITEM, Kind.QUOTE, Kind.MARKUP}), root)
        block = doc.add(Block(f"md-{index + 1}", kinds.get(mapped, Kind.MARKUP),
                              text_source((start + 1, end)), raw, data), parent)
        if parent is root:
            blocks.append(block)
        if token.nesting == 1:
            stack.append((token.type.removesuffix("_open"), block))
    definitions = []
    for index, line in enumerate(lines[front_end:], front_end):
        if re.match(r"^ {0,3}\[(?:\^)?[^]]+\]:\s*", line) and not any(
            start <= index < end for start, end in protected
        ):
            definitions.append(index + 1)
    doc.metadata["definition_lines"] = definitions
    definition_ranges = []
    for first in definitions:
        last = first
        while last < len(lines):
            if lines[last].startswith(("    ", "\t")):
                last += 1
            elif not lines[last] and last + 1 < len(lines) and lines[last + 1].startswith(("    ", "\t")):
                last += 2
            else:
                break
        if definition_ranges and first <= definition_ranges[-1][1] + 1:
            definition_ranges[-1][1] = max(last, definition_ranges[-1][1])
        else:
            definition_ranges.append([first, last])

    details = []
    open_details = []
    for block in blocks:
        if block.data["role"] == "html_distribution_note":
            open_details.append(block)
        if re.match(r"^\s*</details\s*>", block.text, re.I) and open_details:
            opener = open_details.pop()
            first, last = opener.source["lines"][0], block.source["lines"][1]
            if not open_details:
                opener.source["lines"] = [first, last]
                opener.text = "\n".join(lines[first - 1:last])
                details.append((first, last, opener))
    for first, last, opener in details:
        blocks = [block for block in blocks if block is opener or not first <= block.source["lines"][0] <= last]
    for first, last in definition_ranges:
        blocks = [block for block in blocks if not first <= block.source["lines"][0] <= last]
        blocks.append(doc.add(Block(f"definitions-{first}", Kind.METADATA, text_source((first, last)),
                                    "\n".join(lines[first - 1:last]), {"role": "definitions"}), root))

    for reference in doc.metadata["references"]:
        path_hint = PurePosixPath(reference["target"])
        if not path_hint.is_absolute() and ".." not in path_hint.parts and "://" not in reference["target"]:
            reference["local"] = bool(path_hint.parts and (path.parent / str(path_hint)).is_file())
    def inline_images(elements):
        for token in elements:
            if token.type == "image":
                yield unquote(token.attrGet("src") or "")
            yield from inline_images(token.children or [])

    for target in set(inline_images(tokens)):
        relative = PurePosixPath(target)
        asset = (path.parent / str(relative)).resolve()
        if (not relative.is_absolute() and ".." not in relative.parts
                and asset.is_relative_to(path.parent.resolve()) and asset.is_file()
                and asset.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}):
            doc.relative_assets[Path(*relative.parts)] = asset
    doc.order(root, sorted(blocks, key=lambda block: block.source["lines"]))
    # Preserve the source Markdown dialect and its exact whitespace in the body.
    doc.markdown_source = "\n".join(lines[front_end:]).lstrip("\n")
    if doc.markdown_source and not doc.markdown_source.endswith("\n"):
        doc.markdown_source += "\n"
