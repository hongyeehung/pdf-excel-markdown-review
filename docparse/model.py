"""Source-grounded document ontology shared by the PDF and XLSX adapters."""

from dataclasses import dataclass, field
from enum import StrEnum
from html import escape
from pathlib import Path
import hashlib
import json


class Kind(StrEnum):
    PAGE = "page"
    SHEET = "sheet"
    HEADING = "heading"
    TEXT = "paragraph"
    HEADER = "running_header"
    FOOTER = "running_footer"
    TABLE = "table"
    CELL = "cell"
    FIGURE = "figure"
    CAPTION = "caption"
    FOOTNOTE = "footnote"
    DRAWING = "drawing"


class Relation(StrEnum):
    CONTAINS = "contains"
    PRECEDES = "precedes"
    CONTINUES = "continues"
    REFERENCES = "references"
    CAPTION_OF = "caption_of"
    NOTE_FOR = "note_for"
    EMBEDDED_IN = "embedded_in"
    ANCHORED_TO = "anchored_to"
    MERGED_INTO = "merged_into"
    TABLE_TITLE_OF = "table_title_of"
    BELONGS_TO_SECTION = "belongs_to_section"


ENDPOINTS = {
    Relation.CONTAINS: ({Kind.PAGE, Kind.SHEET, Kind.TABLE, Kind.DRAWING}, None),
    Relation.PRECEDES: (None, None),
    Relation.CONTINUES: ({Kind.TABLE}, {Kind.TABLE}),
    Relation.REFERENCES: ({Kind.CELL}, {Kind.CELL}),
    Relation.CAPTION_OF: ({Kind.CAPTION}, {Kind.FIGURE}),
    Relation.NOTE_FOR: ({Kind.FOOTNOTE}, {Kind.CELL, Kind.TEXT}),
    Relation.EMBEDDED_IN: ({Kind.FIGURE}, {Kind.CELL}),
    Relation.ANCHORED_TO: ({Kind.FIGURE, Kind.DRAWING}, {Kind.CELL}),
    Relation.MERGED_INTO: ({Kind.CELL}, {Kind.CELL}),
    Relation.TABLE_TITLE_OF: ({Kind.HEADING}, {Kind.TABLE}),
    Relation.BELONGS_TO_SECTION: ({Kind.HEADING, Kind.TEXT, Kind.TABLE, Kind.FIGURE, Kind.CAPTION, Kind.FOOTNOTE},
                                  {Kind.HEADING}),
}


@dataclass
class Block:
    id: str
    kind: Kind
    source: dict
    text: str = ""
    data: dict = field(default_factory=dict)

    @property
    def bbox(self):
        return self.source["bbox"]


class Document:
    def __init__(self, name: str, media: Path):
        self.name = name
        self.media = media
        self.nodes: dict[str, Block] = {}
        self.edges: list[dict] = []
        self.warnings: list[dict] = []
        self.sections: list[Block] = []

    def add(self, block: Block, parent: Block | None = None) -> Block:
        if block.id in self.nodes:
            raise ValueError(f"Duplicate block ID: {block.id}")
        self.nodes[block.id] = block
        if parent is not None:
            self.link(parent, Relation.CONTAINS, block)
        if block.kind in {Kind.PAGE, Kind.SHEET}:
            self.sections.append(block)
        return block

    def link(self, source, rel, target, **evidence):
        allowed_source, allowed_target = ENDPOINTS[rel]
        if (
            source.id not in self.nodes or target.id not in self.nodes
            or source.id == target.id
            or (allowed_source and source.kind not in allowed_source)
            or (allowed_target and target.kind not in allowed_target)
        ):
            raise ValueError(f"Invalid {rel}: {source.id} -> {target.id}")
        self.edges.append({"from": source.id, "type": rel, "to": target.id, "evidence": evidence})

    def order(self, section, blocks):
        section.data["reading_order"] = [block.id for block in blocks]
        for before, after in zip(blocks, blocks[1:]):
            self.link(before, Relation.PRECEDES, after, scope=section.id)

    def warn(self, code, **details):
        self.warnings.append({"code": code, **details})

    def asset(self, contents, suffix):
        self.media.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(contents).hexdigest() + suffix.lower()
        path = self.media / name
        if not path.exists():
            path.write_bytes(contents)
        return "media/" + name

    def write(self, directory):
        from dataclasses import asdict

        graph = {
            "schema_version": 1,
            "source": self.name,
            "sections": [section.id for section in self.sections],
            "nodes": [asdict(node) for node in self.nodes.values()],
            "relations": self.edges,
            "warnings": self.warnings,
        }
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "document.json").write_text(
            json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (directory / "document.md").write_text(markdown(self), encoding="utf-8")
        (directory / "document.final.md").write_text(markdown(self, final=True), encoding="utf-8")


def _html_text(text):
    return escape(str(text)).replace("\n", "<br>")


def _html_figure(block):
    alt = escape(" ".join((block.data.get("alt") or block.text or block.id).split()))
    path = block.data.get("asset")
    if not path:
        return alt
    if Path(path).suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}:
        return f'<img src="{escape(path)}" alt="{alt}">'
    return f'<a href="{escape(path)}">{alt}</a>'


def _html_table(block, doc, embedded, cells=None):
    if cells is None:
        cells = [doc.nodes[cell_id] for cell_id in block.data["cells"]]
    rows, columns = block.data["shape"]
    if rows * columns > 50_000:
        return "\n".join(
            f'- {escape(cell.source.get("address", cell.id))} | {_html_text(cell.text)}'
            + "".join(_html_figure(image) for image in embedded.get(cell.id, []))
            for cell in cells
        )
    by_position = {(c.data["row"], c.data["col"]): c for c in cells}
    occupied = set()
    result = ["<table>"]
    for row in range(rows):
        result.append("<tr>")
        for col in range(columns):
            if (row, col) in occupied:
                continue
            cell = by_position.get((row, col))
            if cell is None:
                result.append("<td></td>")
                continue
            rowspan = cell.data.get("rowspan", 1)
            colspan = cell.data.get("colspan", 1)
            attributes = ""
            if rowspan > 1:
                attributes += f' rowspan="{rowspan}"'
            if colspan > 1:
                attributes += f' colspan="{colspan}"'
            content = _html_text(cell.text)
            for image in embedded.get(cell.id, []):
                content += _html_figure(image)
                if image.text and image.text != image.data.get("alt"):
                    content += "<br>" + _html_text(image.text)
            result.append(f"<td{attributes}>{content}</td>")
            occupied.update((r, c) for r in range(row, row + rowspan)
                            for c in range(col, col + colspan))
        result.append("</tr>")
    return "\n".join(result + ["</table>"])


def markdown(doc, *, final=False, table_views=None):
    result = [f"# {escape(doc.name)}"]
    embedded = {}
    embedded_ids = set()
    continuation = {}
    outgoing = {}
    attached = set()
    for edge in doc.edges:
        outgoing.setdefault(edge["from"], []).append(edge)
        if edge["type"] == Relation.EMBEDDED_IN:
            figure = doc.nodes[edge["from"]]
            embedded.setdefault(edge["to"], []).append(figure)
            embedded_ids.add(figure.id)
        elif edge["type"] == Relation.CONTINUES:
            continuation[edge["to"]] = edge["from"]
        elif edge["type"] == Relation.CONTAINS and doc.nodes[edge["from"]].kind == Kind.TABLE:
            attached.add(edge["to"])
    if final:
        from .final_layout import final_sections, joined_table, table_continuations

        if table_views is None:
            table_views = table_continuations(doc)
        sections = final_sections(doc, table_views, embedded_ids)
    else:
        sections = [(section, [doc.nodes[key] for key in section.data["reading_order"]])
                    for section in doc.sections]
    for section, blocks in sections:
        if not final or section.kind == Kind.SHEET:
            result.append(f"## {escape(section.text)}")
        if not final and section.data.get("route") == "page_ocr":
            page_blocks = [doc.nodes[key] for key in section.data["reading_order"]]
            lines = [line for block in page_blocks if block.data.get("method") == "page_ocr"
                     for line in block.data.get("ocr_lines", (block.data,))]
            review_count = sum(line["ocr_score"] < 65 for line in lines)
            tables = sum(block.kind == Kind.TABLE for block in page_blocks)
            feedback = []
            if review_count:
                feedback.append(f"表外 OCR 有 {review_count}/{len(lines)} 行置信分低于 65。")
            if tables:
                feedback.append(f"{tables} 张扫描表格可在 JSON 中对照原页 OCR 和表区 OCR。")
            if not lines and not tables:
                feedback.append("没有可用的 OCR 文本。")
            if feedback:
                result.append("> " + " ".join(feedback))
            if scan := section.data.get("scan_reference"):
                result.append(f'<a href="{escape(scan)}">查看原始扫描页</a>')
        if final and not blocks and (scan := section.data.get("scan_reference")):
            result.append(f'<a href="{escape(scan)}">查看原始扫描页 {escape(section.text)}</a>')
        for block in blocks:
            if block.kind in {Kind.HEADER, Kind.FOOTER} or block.id in embedded_ids:
                continue
            result.append(f'<a id="{escape(block.id)}"></a>')
            if block.kind == Kind.TABLE:
                if final and table_views.get(block.id, {}).get("nextTable"):
                    stitched, cells = joined_table(doc, block, table_views)
                    result.append(_html_table(stitched, doc, embedded, cells))
                    continue
                if not final and (previous := continuation.get(block.id)):
                    previous_page = doc.nodes[previous].source["page"]
                    result.append(f"[续接第 {previous_page} 页](#{previous})")
                result.append(_html_table(block, doc, embedded))
            elif block.kind in {Kind.FIGURE, Kind.DRAWING}:
                pending = [block]
                while pending:
                    drawing = pending.pop()
                    if drawing.kind == Kind.FIGURE:
                        result.append(_html_figure(drawing))
                    if drawing.source.get("address"):
                        result.append(f'`{drawing.source["address"]}`')
                    if drawing.text:
                        result.append(_html_text(drawing.text))
                    children = [
                        doc.nodes[edge["to"]] for edge in outgoing.get(drawing.id, [])
                        if edge["type"] == Relation.CONTAINS
                    ]
                    pending.extend(reversed(children))
            elif block.text:
                prefix = "### " if block.kind == Kind.HEADING else ""
                result.append(prefix + _html_text(block.text))
    for cell_id, figures in embedded.items():
        cell = doc.nodes[cell_id]
        if cell_id in attached:
            continue
        result.append(f'**{_html_text(cell.source.get("sheet", ""))} {cell.source["address"]}**')
        result.extend(_html_figure(figure) for figure in figures)
    return "\n\n".join(result) + "\n"
