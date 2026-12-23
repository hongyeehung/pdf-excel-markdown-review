"""Read WordprocessingML in document order, keeping logical source coordinates."""

from collections import defaultdict
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .model import Block, Kind, Relation
from .text_formats import literal

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
PART = "word/document.xml"
SKIP = {"del", "moveFrom", "pPr", "rPr", "sdtPr", "tblPr", "trPr", "tcPr"}


def local(tag):
    return tag.rsplit("}", 1)[-1]


def word(tag):
    return f"{{{W}}}{tag}"


def property_of(element, name):
    return element.get(word(name)) if element is not None else None


def story(element, names):
    for child in element:
        tag = local(child.tag)
        if tag in names:
            yield child
        elif tag in {"sdt", "sdtContent", "customXml", "ins", "moveTo"}:
            yield from story(child, names)


def run_visible(run):
    props = run.find(word("rPr"))
    if props is None:
        return True
    return all(property_of(node, "val") in {"0", "false", "off"} for node in props
               if local(node.tag) in {"vanish", "webHidden"})


def visible_elements(node, *, allow_hidden=False):
    if local(node.tag) in SKIP or (node.tag == word("r") and not allow_hidden and not run_visible(node)):
        return
    yield node
    for child in node:
        yield from visible_elements(child, allow_hidden=allow_hidden)


def visible_text(node):
    parts = []
    for item in visible_elements(node):
        if item.tag in {word("t"), f"{{{M}}}t"}:
            parts.append(item.text or "")
        elif item.tag in {word("br"), word("cr")} and property_of(item, "type") != "page":
            parts.append("\n")
        elif item.tag == word("tab"):
            parts.append("\t")
    return "".join(parts)


class WordReader:
    def __init__(self, package, doc):
        self.package = package
        self.doc = doc
        self.xml = self.read(PART)
        if self.xml is None or self.xml.find(word("body")) is None:
            raise ValueError("DOCX has no supported WordprocessingML body")
        self.parts = set(package.namelist())
        self.relations = self.relationships(PART)
        self.paragraphs = {node: n for n, node in enumerate(self.xml.iter(word("p")), 1)}
        self.tables = {node: n for n, node in enumerate(self.xml.iter(word("tbl")), 1)}
        self.body_tables = 0
        styles = self.read("word/styles.xml")
        self.styles = {} if styles is None else {property_of(node, "styleId"): node
                                                 for node in styles.findall(word("style"))}
        self.note_targets = defaultdict(list)
        self.comment_targets = defaultdict(list)
        self.comment_text = defaultdict(list)
        active_comments = set()
        for item in visible_elements(self.xml):
            tag = local(item.tag)
            if tag == "commentRangeStart":
                active_comments.add(property_of(item, "id"))
            elif tag == "commentRangeEnd":
                active_comments.discard(property_of(item, "id"))
            elif item.tag == word("t"):
                for key in active_comments:
                    self.comment_text[key].append(item.text or "")

    def read(self, name):
        try:
            return ET.fromstring(self.package.read(name))
        except KeyError:
            return None

    def relationships(self, part):
        folder, name = posixpath.split(part)
        root = self.read(posixpath.join(folder, "_rels", name + ".rels"))
        return {} if root is None else {item.get("Id"): item.attrib for item in root}

    def styles_for(self, p):
        props = p.find(word("pPr"))
        style_id = property_of(props.find(word("pStyle")), "val") if props is not None else None
        ids = set()
        while style_id and style_id not in ids:
            ids.add(style_id)
            style = self.styles.get(style_id)
            yield style_id, style
            style_id = property_of(style.find(word("basedOn")), "val") if style is not None else None

    def role(self, p):
        props = p.find(word("pPr"))
        if props is not None and props.find(word("numPr")) is not None:
            return Kind.LIST_ITEM, None
        styles = list(self.styles_for(p))
        for style_id, style in styles:
            name = property_of(style.find(word("name")), "val") if style is not None else style_id
            label = (name or style_id).lower()
            if label == "title":
                return Kind.HEADING, 1
            if label == "caption":
                return Kind.CAPTION, None
            if label.startswith("list"):
                return Kind.LIST_ITEM, None
        for candidate in [props, *(style.find(word("pPr")) for _, style in styles if style is not None)]:
            if candidate is not None and (level := property_of(candidate.find(word("outlineLvl")), "val")):
                if level.isdigit() and int(level) <= 8:
                    return Kind.HEADING, int(level) + 1
        for style_id, _ in styles:
            if match := re.fullmatch(r"Heading(\d)", style_id, re.I):
                return Kind.HEADING, int(match[1])
        return Kind.TEXT, None

    def figure(self, drawing, parent, source, index):
        key = next((node.get(f"{{{R}}}embed") for node in drawing.iter() if local(node.tag) == "blip"), None)
        info = self.relations.get(key, {})
        target = info.get("Target", "")
        if info.get("TargetMode") == "External":
            self.doc.warn("external_word_image", **source)
            return None
        part = posixpath.normpath(posixpath.join("word", target)).lstrip("/")
        if part not in self.parts:
            return None
        properties = next((node for node in drawing.iter() if local(node.tag) == "docPr"), None)
        alt = (properties.get("descr") or properties.get("title")) if properties is not None else ""
        asset = self.doc.asset(self.package.read(part), PurePosixPath(part).suffix)
        figure = self.doc.add(Block(f"p{source['paragraph']}-figure-{index}", Kind.FIGURE,
                                    {**source, "media_part": part}, data={"asset": asset, "alt": alt or "",
                                    "floating": any(local(node.tag) == "anchor" for node in drawing.iter())}), parent)
        if parent.kind == Kind.CELL:
            self.doc.link(figure, Relation.EMBEDDED_IN, parent, method="ooxml_drawing")
        return figure

    def inline(self, p):
        refs = []
        children = []

        def walk(node):
            tag = local(node.tag)
            if tag in SKIP or (node.tag == word("r") and not run_visible(node)):
                return ""
            if tag == "oMath":
                math = visible_text(node)
                children.append(("formula", math))
                return "`" + math.replace("`", "\\`") + "`"
            if tag == "t":
                return literal(node.text or "")
            if tag == "tab":
                return "\t"
            if tag in {"br", "cr"}:
                return "  \n" if property_of(node, "type") != "page" else ""
            if tag in {"footnoteReference", "endnoteReference"}:
                name = "footnote" if tag.startswith("foot") else "endnote"
                key = name + "-" + property_of(node, "id")
                refs.append(key)
                return f"[^{key}]"
            body = "".join(walk(child) for child in node)
            if tag == "hyperlink" and body:
                info = self.relations.get(node.get(f"{{{R}}}id"), {})
                anchor = property_of(node, "anchor")
                url = info.get("Target", "")
                if anchor:
                    url += "#" + anchor
                if url and urlsplit(url).scheme in {"", "https", "http", "mailto"} and not url.startswith("//"):
                    children.append(("link", url))
                    return f"[{body}](<{url.replace('>', '%3E')}>)"
            return body

        return walk(p), refs, children

    def paragraph(self, p, parent, extra=None):
        ordinal = self.paragraphs[p]
        source = {"part": PART, "paragraph": ordinal, **(extra or {})}
        text = visible_text(p)
        md, refs, inline = self.inline(p)
        kind, level = self.role(p)
        blocks = []
        for index, node in enumerate((n for n in visible_elements(p) if n.tag == word("drawing")), 1):
            if figure := self.figure(node, parent, source, index):
                blocks.append(figure)
        if text.strip() or md.strip():
            prefix = "#" * level + " " if level else ("1. " if kind == Kind.LIST_ITEM else "")
            data = {"markdown": prefix + md, "inline": [{"kind": k, "value": v} for k, v in inline]}
            if level:
                data["level"] = level
            block = self.doc.add(Block(f"p{ordinal}", kind, source, text, data), parent)
            blocks.insert(0, block)
            for key in refs:
                self.note_targets[key].append(block)
            for node in visible_elements(p):
                if local(node.tag) in {"commentRangeStart", "commentRangeEnd", "commentReference"}:
                    key = property_of(node, "id")
                    if block not in self.comment_targets[key]:
                        self.comment_targets[key].append(block)
        return blocks

    def table(self, xml, parent, table_source):
        number = self.tables[xml]
        source = {"part": PART, "table": number, **table_source}
        grid = xml.find(word("tblGrid"))
        width = len(grid) if grid is not None else 0
        rows = list(story(xml, {"tr"}))
        table = self.doc.add(Block(f"table-{number}", Kind.TABLE, source, data={
            "cells": [], "shape": [len(rows), width], "header_rows": 0,
        }), parent)
        previous = {}
        for row_no, row in enumerate(rows):
            props = row.find(word("trPr"))
            col = int(property_of(props.find(word("gridBefore")), "val") or 0) if props is not None else 0
            if (props is not None and props.find(word("tblHeader")) is not None
                    and property_of(props.find(word("tblHeader")), "val") not in {"0", "off", "false"}
                    and table.data["header_rows"] == row_no):
                table.data["header_rows"] += 1
            current = {}
            for tc in story(row, {"tc"}):
                props = tc.find(word("tcPr"))
                span = int(property_of(props.find(word("gridSpan")), "val") or 1) if props is not None else 1
                span = max(span, 1)
                merge = props.find(word("vMerge")) if props is not None else None
                merge_key = col, span
                if merge is not None and property_of(merge, "val") != "restart" and merge_key in previous:
                    cell = previous[merge_key]
                    cell.data["rowspan"] += 1
                    current[merge_key] = cell
                    col += span
                    continue
                coordinates = {**source, "row": row_no + 1, "column": col + 1}
                contents = list(story(tc, {"p", "tbl"}))
                text = "\n".join(visible_text(p) for p in contents if p.tag == word("p")).strip("\n")
                cell = self.doc.add(Block(f"{table.id}-r{row_no + 1}c{col + 1}", Kind.CELL, coordinates,
                                          text, {"row": row_no, "col": col, "rowspan": 1,
                                                 "colspan": span, "tables": []}), table)
                table.data["cells"].append(cell.id)
                for node in contents:
                    if node.tag == word("tbl"):
                        nested = self.table(node, cell, {"parent_table": number, "parent_row": row_no + 1,
                                                        "parent_column": col + 1})
                        cell.data["tables"].append(nested.id)
                    else:
                        self.paragraph(node, cell, {"table": number, "row": row_no + 1, "column": col + 1})
                if merge is not None:
                    current[merge_key] = cell
                col += span
            width = max(width, col)
            previous = current
        table.data["shape"][1] = width
        return table

    def annotations(self, root):
        result = []
        for kind in ("footnote", "endnote", "comment"):
            part = f"word/{kind}s.xml"
            xml = self.read(part)
            if xml is None:
                continue
            for node in xml.findall(word(kind)):
                identifier = property_of(node, "id")
                if not identifier or identifier.startswith("-"):
                    continue
                text = "\n".join(visible_text(p) for p in node.iter(word("p"))).strip()
                key = f"{kind}-{identifier}"
                targets = (self.comment_targets[identifier] if kind == "comment" else self.note_targets[key])
                source = {"part": part, "annotation": identifier}
                block = self.doc.add(Block(key, Kind.COMMENT if kind == "comment" else Kind.FOOTNOTE,
                                           source, text, {"markdown": f"[^{key}]: {literal(text)}",
                                                          "author": property_of(node, "author")}), root)
                for target in targets:
                    evidence = {"method": "ooxml_reference"}
                    if kind == "comment":
                        evidence["anchor"] = "".join(self.comment_text[identifier])
                        block.data["anchor"] = evidence["anchor"]
                    self.doc.link(block, Relation.NOTE_FOR, target, **evidence)
                if kind != "comment" and targets:
                    result.append(block)
        return result

    def parse(self):
        body = self.xml.find(word("body"))
        root = self.doc.add(Block("word", Kind.DOCUMENT, {"part": PART}, self.doc.name))
        blocks = []
        latest_figure = None
        for item in story(body, {"p", "tbl"}):
            if item.tag == word("tbl"):
                self.body_tables += 1
                blocks.append(self.table(item, root, {"body_table": self.body_tables}))
                latest_figure = None
                continue
            for block in self.paragraph(item, root):
                if block.kind == Kind.FIGURE:
                    latest_figure = block
                elif block.kind == Kind.CAPTION and latest_figure is not None:
                    self.doc.link(block, Relation.CAPTION_OF, latest_figure, method="caption_style")
                    latest_figure = None
                else:
                    latest_figure = None
                blocks.append(block)
        self.doc.order(root, [*blocks, *self.annotations(root)])
        insets = []
        for name in sorted(self.parts):
            if not re.fullmatch(r"word/(header|footer)\d+\.xml", name):
                continue
            xml = self.read(name)
            insets.append({"part": name, "text": "\n".join(visible_text(p) for p in xml.iter(word("p")))})
        self.doc.metadata.update(format="DOCX", view="final_visible_body", running_matter=insets,
                                 comment_count=sum(node.kind == Kind.COMMENT for node in self.doc.nodes.values()))


def parse_word(path, doc):
    with ZipFile(path) as package:
        WordReader(package, doc).parse()
