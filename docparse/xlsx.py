"""Read XLSX as an OPC package so that native cell images and drawings survive."""

from collections import defaultdict
from pathlib import PurePosixPath
import math
import posixpath
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .model import Block, Kind, Relation


CELL = re.compile(r"([A-Z]+)([1-9]\d*)\Z")
IMAGE_FORMULA = re.compile(r'(?:_xlfn\.|_xlws\.)*(IMAGE|DISPIMG)\s*\(\s*(?:"((?:""|[^"])*)")?', re.I)


def tag(node):
    return node.tag.rsplit("}", 1)[-1]


def attribute(node, local, default=None):
    return next((value for key, value in node.attrib.items()
                 if key.rsplit("}", 1)[-1] == local), default)


def address(row, col):
    label = ""
    while col:
        col, remainder = divmod(col - 1, 26)
        label = chr(65 + remainder) + label
    return f"{label}{row}"


def position(reference):
    match = CELL.fullmatch(reference)
    if not match:
        raise ValueError(f"Invalid Excel cell reference: {reference}")
    column = 0
    for letter in match.group(1):
        column = column * 26 + ord(letter) - 64
    return int(match.group(2)), column


def range_bounds(reference):
    first, _, last = reference.partition(":")
    return (*position(first), *position(last or first))


def rect_text(rect):
    first, last = address(*rect[:2]), address(*rect[2:])
    return f"{first}:{last}" if first != last else first


def plain_string(node):
    if node is None:
        return ""
    return (node.findtext("{*}t") or "") + "".join(run.findtext("{*}t", "") for run in node.findall("{*}r"))


class Package:
    def __init__(self, archive):
        self.archive = archive
        self.parts = {}
        for info in archive.infolist():
            # Some Excel writers serialize the RichValue relationship with a leading slash.
            name = info.filename.lstrip("/")
            if name in self.parts:
                raise ValueError(f"Duplicate XLSX package part: {name}")
            self.parts[name] = info

    def xml(self, path):
        if path is None or path not in self.parts:
            return None
        info = self.parts[path]
        if info.file_size > 128 * 1024 * 1024:
            raise ValueError(f"XLSX XML part exceeds 128 MiB: {path}")
        return ET.fromstring(self.archive.read(info))

    def relationships(self, part):
        parent, name = posixpath.split(part)
        root = self.xml(posixpath.join(parent, "_rels", name + ".rels"))
        result = {}
        for node in root if root is not None else ():
            target = node.attrib["Target"]
            external = node.get("TargetMode") == "External"
            if not external:
                target = (posixpath.normpath(target.lstrip("/")) if target.startswith("/")
                          else posixpath.normpath(posixpath.join(parent, target)))
            result[node.attrib["Id"]] = (node.attrib["Type"].rsplit("/", 1)[-1], target, external)
        return result

    def part(self, relationships, kind, default=None):
        return next((target for rel, target, external in relationships.values()
                     if rel.casefold() == kind.casefold() and not external), default)

    def image(self, doc, relationship):
        if relationship is None:
            return {}
        _, target, external = relationship
        if external:
            return {"external_target": target}
        if target not in self.parts:
            return {"part": target}
        suffix = PurePosixPath(target).suffix
        if not re.fullmatch(r"\.[a-zA-Z0-9]{1,8}", suffix):
            suffix = ".bin"
        info = self.parts[target]
        if info.file_size > 64 * 1024 * 1024:
            doc.warn("xlsx_media_too_large", part=target, size=info.file_size)
            return {"part": target}
        return {"asset": doc.asset(self.archive.read(info), suffix), "part": target}


def rich_images(package, doc, relationships):
    metadata = package.xml(package.part(relationships, "sheetMetadata", "xl/metadata.xml"))
    data = package.xml(package.part(relationships, "rdRichValue", "xl/richData/rdrichvalue.xml"))
    structure = package.xml(package.part(relationships, "rdRichValueStructure", "xl/richData/rdrichvaluestructure.xml"))
    rel_part = package.part(relationships, "richValueRel", "xl/richData/richValueRel.xml")
    relations = package.xml(rel_part)
    if any(part is None for part in (metadata, data, structure, relations)):
        return {}
    slots = relations.findall("{*}rel")
    package_rels = package.relationships(rel_part)
    records = data.findall("{*}rv")
    structures = structure.findall("{*}s")
    future = metadata.findall("{*}futureMetadata")
    future = next((item.findall("{*}bk") for item in future if item.get("name") == "XLRICHVALUE"), [])
    types = metadata.findall("{*}metadataTypes/{*}metadataType")
    images = {}

    def at(sequence, value):
        index = int(value)
        if index < 0:
            raise IndexError(index)
        return sequence[index]

    for index, book in enumerate(metadata.findall("{*}valueMetadata/{*}bk"), 1):
        for record in book.findall("{*}rc"):
            try:
                type_index = int(record.attrib["t"])
                if type_index < 1 or types[type_index - 1].get("name") != "XLRICHVALUE":
                    continue
                future_record = at(future, record.attrib["v"]).find(".//{*}rvb")
                value = at(records, future_record.attrib["i"])
                spec = at(structures, value.attrib["s"])
                if spec.get("t") != "_localImage":
                    continue
                keys = [key.attrib["n"] for key in spec.findall("{*}k")]
                payload = dict(zip(keys, (entry.text for entry in value.findall("{*}v"))))
                slot = at(slots, payload["_rvRel:LocalImageIdentifier"])
            except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                doc.warn("xlsx_rich_image_mapping_invalid", metadata_index=index)
                continue
            images[str(index)] = {
                **package.image(doc, package_rels.get(attribute(slot, "id"))),
                "method": "excel_rich_value", "alt": payload.get("Text"), "metadata_index": index,
            }
    return images


def cell_image_store(package, doc):
    part = next((name for name in sorted(package.parts) if name.casefold() == "xl/cellimages.xml"), None)
    root = package.xml(part)
    if root is None:
        return {}
    relationships = package.relationships(part)
    images = {}
    for picture in root.iterfind(".//{*}pic"):
        properties = picture.find(".//{*}cNvPr")
        blip = picture.find(".//{*}blip")
        if properties is None or blip is None or not properties.get("name"):
            continue
        name = properties.attrib["name"]
        images[name] = {**package.image(doc, relationships.get(attribute(blip, "embed"))),
                        "method": "wps_dispimg", "alt": properties.get("descr"), "image_id": name}
    return images


def cell_value(cell, shared):
    cell_type = cell.get("t", "n")
    raw = cell.findtext("{*}v")
    if cell_type == "s" and raw is not None:
        index = int(raw)
        if not 0 <= index < len(shared):
            raise ValueError(f"Invalid XLSX shared string index: {raw}")
        value = shared[index]
    elif cell_type == "inlineStr":
        value = plain_string(cell.find("{*}is"))
    elif raw is not None and cell_type == "b":
        value = raw == "1"
    elif raw is not None and cell_type == "n":
        # Keep exact XML representation as well for large/rounded identifiers.
        value = float(raw) if any(c in raw.lower() for c in ".e") else int(raw)
        if isinstance(value, float) and not math.isfinite(value):
            value = raw
    else:
        value = raw
    if isinstance(value, bool):
        text = "TRUE" if value else "FALSE"
    else:
        text = raw if cell_type == "n" else value
    data = {"value": value, "cell_type": cell_type, "style_index": cell.get("s")}
    if cell_type == "n" and raw is not None:
        data["raw_value"] = raw
    formula = cell.find("{*}f")
    if formula is not None:
        data["formula"] = formula.text or ""
        if formula.attrib:
            data["formula_attributes"] = dict(formula.attrib)
    return str(text) if text is not None else "", data


def anchor_geometry(anchor):
    result = {"type": tag(anchor), "edit_as": anchor.get("editAs")}
    for name in ("from", "to"):
        marker = anchor.find(f"{{*}}{name}")
        if marker is not None:
            result[name] = {
                "address": address(int(marker.findtext("{*}row")) + 1, int(marker.findtext("{*}col")) + 1),
                "row_offset_emu": int(marker.findtext("{*}rowOff", "0")),
                "col_offset_emu": int(marker.findtext("{*}colOff", "0")),
            }
    for name in ("pos", "ext"):
        marker = anchor.find(f"{{*}}{name}")
        if marker is not None:
            result[name] = {key: int(value) for key, value in marker.attrib.items()}
    return result


DRAWING_TAGS = {"pic", "sp", "grpSp", "cxnSp", "graphicFrame", "contentPart"}


def drawings(package, doc, section, sheet, root, worksheet_part):
    relationships = package.relationships(worksheet_part)
    draw_index = 0
    for declaration in root.findall("{*}drawing"):
        drawing = relationships.get(attribute(declaration, "id"))
        if drawing is None or drawing[2]:
            doc.warn("xlsx_drawing_relationship_missing", sheet=sheet)
            continue
        _, part, _ = drawing
        contents = package.xml(part)
        if contents is None:
            doc.warn("xlsx_drawing_part_missing", sheet=sheet, part=part)
            continue
        media = package.relationships(part)

        def add(item, parent, identifier, layer, geometry):
            item_tag = tag(item)
            children = [child for child in item if tag(child) in DRAWING_TAGS] if item_tag == "grpSp" else []
            properties = next((child.find("{*}cNvPr") for child in item if tag(child).startswith("nv")), None)
            name = properties.get("name") if properties is not None else None
            alt = properties.get("descr") if properties is not None else None
            text_body = item.find("{*}txBody")
            text = "" if text_body is None else "\n".join(
                "".join(node.text or "" for node in paragraph.iterfind(".//{*}t"))
                for paragraph in text_body.findall("{*}p")
            )
            transform = next((child.find("{*}xfrm") for child in item
                              if tag(child) in {"spPr", "grpSpPr"}), None)
            kind = Kind.FIGURE if item_tag == "pic" else Kind.DRAWING
            data = {"method": "drawingml", "drawing_type": item_tag, "layer": layer,
                    "name": name, "alt": alt}
            source = {"sheet": sheet, "part": part}
            if geometry is not None:
                data["anchor"] = geometry
                if "from" in geometry:
                    source["address"] = geometry["from"]["address"]
            if transform is not None:
                data["transform"] = {"attributes": dict(transform.attrib),
                                     "children": {tag(child): dict(child.attrib) for child in transform}}
            if kind == Kind.FIGURE:
                blip = item.find(".//{*}blip")
                relation_id = (attribute(blip, "embed") or attribute(blip, "link")) if blip is not None else None
                data.update(package.image(doc, media.get(relation_id)))
                if "asset" not in data and "external_target" not in data:
                    doc.warn("xlsx_drawing_image_unresolved", sheet=sheet, object=identifier)
            block = doc.add(Block(identifier, kind, source, text, data), parent)
            for index, child in enumerate(children):
                add(child, block, f"{identifier}-{index + 1}", [*layer, index], None)
            return block

        for anchor in contents:
            if tag(anchor) not in {"oneCellAnchor", "twoCellAnchor", "absoluteAnchor"}:
                continue
            geometry = anchor_geometry(anchor)
            for item in anchor:
                if tag(item) not in DRAWING_TAGS:
                    continue
                draw_index += 1
                yield add(item, section, f"{section.id}-drawing{draw_index}", [draw_index - 1], geometry)


def grid_regions(cells, explicit_tables, merges):
    """Connected occupied row/column bands, retaining explicit Excel table ranges."""
    def inside(rect, point):
        return rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]

    def bands(items, start, end):
        group, high = [], -1
        for item in sorted(items, key=start):
            if group and start(item) > high + 1:
                yield group
                group, high = [], -1
            group.append(item)
            high = max(high, end(item))
        if group:
            yield group

    available = set(cells)
    for name, rect in explicit_tables:
        points = {point for point in available if inside(rect, point)}
        available -= points
        yield name, rect, sorted(points), "native_excel_table"
    spans = {point: merges.get(point, (*point, *point)) for point in available}
    for band in bands(available, lambda pt: spans[pt][0], lambda pt: spans[pt][2]):
        for group in bands(band, lambda pt: spans[pt][1], lambda pt: spans[pt][3]):
            rects = [spans[point] for point in group]
            rect = (min(r[0] for r in rects), min(r[1] for r in rects),
                    max(r[2] for r in rects), max(r[3] for r in rects))
            yield None, rect, sorted(group), "occupied_grid"


def parse_xlsx(path, doc):
    with ZipFile(path) as archive:
        package = Package(archive)
        workbook_part = package.part(package.relationships(""), "officeDocument", "xl/workbook.xml")
        root = package.xml(workbook_part)
        if root is None:
            raise ValueError("Missing workbook.xml")
        relationships = package.relationships(workbook_part)
        strings = package.xml(package.part(relationships, "sharedStrings"))
        shared = [plain_string(item) for item in strings] if strings is not None else []
        rich = rich_images(package, doc, relationships)
        wps = cell_image_store(package, doc)
        for index, declaration in enumerate(root.findall("{*}sheets/{*}sheet"), 1):
            sheet = declaration.attrib["name"]
            relationship = relationships.get(attribute(declaration, "id"))
            if relationship is None or relationship[0] != "worksheet":
                doc.warn("xlsx_non_worksheet_sheet_skipped", sheet=sheet)
                continue
            part = relationship[1]
            worksheet = package.xml(part)
            if worksheet is None:
                doc.warn("xlsx_worksheet_missing", sheet=sheet, part=part)
                continue
            source = {"sheet": sheet, "part": part}
            section = doc.add(Block(f"s{index}", Kind.SHEET, source, sheet,
                                    {"state": declaration.get("state", "visible")}))
            cells = {}
            merges = {rect[:2]: rect for rect in
                      (range_bounds(item.attrib["ref"]) for item in worksheet.findall("{*}mergeCells/{*}mergeCell"))}
            section.data["merge_ranges"] = [rect_text(rect) for rect in merges.values()]

            def ensure_cell(ref, text="", data=None):
                point = position(ref)
                if point not in cells:
                    row, col = point
                    bounds = merges.get(point, (*point, *point))
                    cells[point] = doc.add(Block(
                        f"{section.id}-{ref}", Kind.CELL, {**source, "address": ref}, text,
                        {**(data or {}), "sheet_row": row, "sheet_col": col,
                         "rowspan": bounds[2] - row + 1, "colspan": bounds[3] - col + 1},
                    ), section)
                return cells[point]

            images = []
            for cell in worksheet.findall("{*}sheetData/{*}row/{*}c"):
                ref = cell.attrib["r"]
                text, data = cell_value(cell, shared)
                metadata = cell.get("vm")
                image = rich.get(metadata)
                if metadata is not None:
                    data["value_metadata"] = metadata
                formula = IMAGE_FORMULA.match(data.get("formula", "").strip().lstrip("=+"))
                if image is None and formula:
                    function, argument = formula.groups()
                    argument = argument.replace('""', '"') if argument is not None else None
                    if function.upper() == "DISPIMG":
                        image = wps.get(argument, {"method": "wps_dispimg", "image_id": argument})
                    else:
                        image = {"method": "image_formula", "external_target": argument} if argument else {
                            "method": "image_formula"}
                if not text and not image and "formula" not in data and metadata is None:
                    continue
                if image:
                    data["cached_value"] = data["value"]
                    data["value"] = None
                    text = ""
                obj = ensure_cell(ref, text, data)
                if image:
                    figure = doc.add(Block(f"{obj.id}-image", Kind.FIGURE, obj.source.copy(), data=image), section)
                    doc.link(figure, Relation.EMBEDDED_IN, obj, method=image["method"])
                    images.append(figure)
                    if not image.get("asset"):
                        doc.warn("xlsx_cell_image_without_local_asset", sheet=sheet, address=ref, method=image["method"])
                elif metadata is not None:
                    doc.warn("xlsx_cell_metadata_unresolved", sheet=sheet, address=ref, metadata_index=metadata)
            for point in merges:
                ensure_cell(address(*point))

            floating = list(drawings(package, doc, section, sheet, worksheet, part))
            for figure in floating:
                if "address" in figure.source:
                    cell = ensure_cell(figure.source["address"])
                    doc.link(figure, Relation.ANCHORED_TO, cell,
                             method="drawingml_anchor", layer=figure.data["layer"])

            # Keep exact native merge ranges and relate materialized covered cells to their owner.
            covered = set()
            for point, cell in cells.items():
                for start, rect in merges.items():
                    if point == start:
                        break
                    if rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]:
                        doc.link(cell, Relation.MERGED_INTO, cells[start], range=rect_text(rect))
                        covered.add(point)
                        break
            worksheet_rels = package.relationships(part)
            excel_tables = []
            for item in worksheet.findall("{*}tableParts/{*}tablePart"):
                relation = worksheet_rels.get(attribute(item, "id"))
                table = package.xml(relation[1]) if relation and not relation[2] else None
                if table is not None and table.get("ref"):
                    excel_tables.append((table.get("displayName"), range_bounds(table.attrib["ref"])))
            tables = []
            for number, (name, bounds, points, method) in enumerate(
                grid_regions(set(cells) - covered, excel_tables, merges), 1
            ):
                r0, c0, r1, c1 = bounds
                table = doc.add(Block(
                    f"{section.id}-table{number}", Kind.TABLE, {**source, "range": rect_text(bounds)},
                    name or "", {"cells": [], "shape": (r1 - r0 + 1, c1 - c0 + 1), "method": method},
                ), section)
                tables.append(table)
                for point in points:
                    cell = cells[point]
                    cell.data.update(row=point[0] - r0, col=point[1] - c0)
                    table.data["cells"].append(cell.id)
                    doc.link(table, Relation.CONTAINS, cell)
            doc.order(section, tables + images + floating)
    return doc
