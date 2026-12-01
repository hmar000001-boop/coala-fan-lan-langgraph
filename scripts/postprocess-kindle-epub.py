#!/usr/bin/env python3
"""Normalize TeX4ht EPUB output for EPUBCheck and Kindle conversion.

The post-processor repairs TeX4ht table-float wrappers, moves HTML table
captions into ordinary flow-content blocks before their tables, limits both
EPUB 3 navigation and legacy NCX navigation to useful part/chapter levels,
relocates cross-split footnotes to their referring pages, and rasterizes
external TeX4ht SVG math images to high-resolution PNG. It preserves table
values, caption text, footnote text, IDs, and content links.
"""
from __future__ import annotations

import copy
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile
from collections import OrderedDict, defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

XHTML_NS = "http://www.w3.org/1999/xhtml"
EPUB_NS = "http://www.idpf.org/2007/ops"
OPF_NS = "http://www.idpf.org/2007/opf"
DC_NS = "http://purl.org/dc/elements/1.1/"
CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"
NCX_NS = "http://www.daisy.org/z3986/2005/ncx/"

ET.register_namespace("", XHTML_NS)
ET.register_namespace("epub", EPUB_NS)
ET.register_namespace("m", "http://www.w3.org/1998/Math/MathML")
ET.register_namespace("svg", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
ET.register_namespace("dc", DC_NS)


def qname(namespace: str, local: str) -> str:
    return f"{{{namespace}}}{local}"


def package_xhtml_paths(archive: zipfile.ZipFile) -> list[str]:
    """Return XHTML resources in the EPUB, excluding non-content XML files."""
    names = archive.namelist()
    return [
        name
        for name in names
        if name.lower().endswith((".xhtml", ".html", ".htm"))
        and not name.endswith("/")
    ]


def parse_document(data: bytes, name: str) -> ET.ElementTree:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    try:
        return ET.ElementTree(ET.fromstring(data, parser=parser))
    except ET.ParseError as exc:
        raise SystemExit(f"Cannot parse EPUB XHTML {name}: {exc}") from exc


def body_element(tree: ET.ElementTree, path: str) -> ET.Element:
    body = tree.getroot().find(f".//{qname(XHTML_NS, 'body')}")
    if body is None:
        raise SystemExit(f"EPUB XHTML document has no body: {path}")
    return body


def element_ids(tree: ET.ElementTree) -> dict[str, ET.Element]:
    result: dict[str, ET.Element] = {}
    for element in tree.iter():
        identifier = element.attrib.get("id")
        if identifier:
            if identifier in result:
                raise SystemExit(
                    f"Duplicate id {identifier!r} within one XHTML document"
                )
            result[identifier] = element
    return result


def is_noteref(element: ET.Element) -> bool:
    return "noteref" in element.attrib.get(qname(EPUB_NS, "type"), "").split()


def resolve_href(source_path: str, href: str) -> tuple[str, str]:
    """Resolve a same-package href into (document path, decoded fragment)."""
    parsed = urllib.parse.urlsplit(href)
    if parsed.scheme or parsed.netloc:
        return "", ""
    target_path = (
        source_path
        if not parsed.path
        else posixpath.normpath(
            posixpath.join(posixpath.dirname(source_path), urllib.parse.unquote(parsed.path))
        )
    )
    fragment = urllib.parse.unquote(parsed.fragment)
    return target_path, fragment


def is_footnote(element: ET.Element) -> bool:
    return (
        element.tag == qname(XHTML_NS, "aside")
        and "footnote" in element.attrib.get(qname(EPUB_NS, "type"), "").split()
    )


def normalize_table_float_wrappers(
    trees: dict[str, ET.ElementTree],
) -> tuple[set[str], int]:
    """Replace TeX4ht figure wrappers around table floats with valid flow divs.

    TeX4ht's HTML5 profile emits ``<figure class="float"><figcaption>...``
    for LaTeX ``table`` floats. EPUBCheck's EPUB XHTML content model rejects a
    ``table`` in that figure wrapper (RSC-005), even though the source table is
    otherwise well formed. Real figure environments remain semantic ``figure``
    elements; only wrappers that actually contain an XHTML table are changed.
    """
    modified: set[str] = set()
    converted = 0
    for document_path, tree in trees.items():
        for wrapper in tree.getroot().iter():
            if wrapper.tag != qname(XHTML_NS, "figure"):
                continue
            classes = wrapper.attrib.get("class", "").split()
            if "float" not in classes:
                continue
            if not any(child.tag == qname(XHTML_NS, "table") for child in wrapper.iter()):
                continue

            wrapper.tag = qname(XHTML_NS, "div")
            if "table-float" not in classes:
                classes.append("table-float")
            wrapper.set("class", " ".join(classes))

            # A figcaption is only meaningful as a child of figure. Keep its
            # existing text, inline markup, IDs, and classes, but use a normal
            # flow-content div now that the table float is a div container.
            for descendant in wrapper.iter():
                if descendant is wrapper:
                    continue
                if descendant.tag == qname(XHTML_NS, "figcaption"):
                    descendant.tag = qname(XHTML_NS, "div")

            modified.add(document_path)
            converted += 1
    return modified, converted



def normalize_table_captions(
    trees: dict[str, ET.ElementTree],
) -> tuple[set[str], int]:
    """Move HTML table captions immediately before their tables.

    Kindle conversion has a documented failure mode for HTML ``caption``
    elements inside tables. TeX4ht emits these for longtables. Moving the same
    caption node to the table's parent and changing it to a normal flow ``div``
    preserves its text, inline markup, IDs, classes, and reading order.
    """
    modified: set[str] = set()
    converted = 0
    caption_tag = qname(XHTML_NS, "caption")
    for document_path, tree in trees.items():
        # Snapshot tables because moving captions changes the tree while it is
        # being traversed. Only immediate table captions are meaningful here.
        tables = list(tree.getroot().iter(qname(XHTML_NS, "table")))
        for table in tables:
            captions = [child for child in list(table) if child.tag == caption_tag]
            if not captions:
                continue
            parent = next(
                (candidate for candidate in tree.getroot().iter() if table in list(candidate)),
                None,
            )
            if parent is None:
                raise SystemExit(
                    f"Cannot move an HTML table caption without a parent: {document_path}"
                )
            for caption in captions:
                table.remove(caption)
                caption.tag = qname(XHTML_NS, "div")
                classes = caption.attrib.get("class", "").split()
                if "caption" not in classes:
                    classes.append("caption")
                caption.set("class", " ".join(classes))
                # Insert before the table, preserving all original caption
                # content and anchors without retaining Kindle-unsupported
                # table-caption semantics.
                parent.insert(list(parent).index(table), caption)
                converted += 1
            modified.add(document_path)
    return modified, converted


def nav_list_depth(element: ET.Element, depth: int = 0) -> int:
    """Return the maximum nested ol/ul depth below an XHTML navigation node."""
    current = depth + 1 if element.tag in {
        qname(XHTML_NS, "ol"), qname(XHTML_NS, "ul")
    } else depth
    return max(
        [nav_list_depth(child, current) for child in list(element)] or [current]
    )


def prune_xhtml_toc_to_two_levels(
    nav_document: ET.ElementTree, nav_path: str
) -> tuple[bool, int]:
    """Keep TOC part/chapter levels and remove deeper subsection nesting."""
    toc_nodes = [
        node
        for node in nav_document.getroot().iter(qname(XHTML_NS, "nav"))
        if "toc" in node.attrib.get(qname(EPUB_NS, "type"), "").split()
    ]
    if not toc_nodes:
        raise SystemExit(
            f'EPUB navigation document has no nav with epub:type="toc": {nav_path}'
        )
    removed_links = 0
    changed = False

    def prune_list(list_element: ET.Element, depth: int) -> None:
        nonlocal removed_links, changed
        for list_item in list(list_element):
            if list_item.tag != qname(XHTML_NS, "li"):
                continue
            nested_lists = [
                child for child in list(list_item)
                if child.tag in {qname(XHTML_NS, "ol"), qname(XHTML_NS, "ul")}
            ]
            if depth >= 2:
                for nested in nested_lists:
                    removed_links += len(list(nested.iter(qname(XHTML_NS, "a"))))
                    list_item.remove(nested)
                    changed = True
            else:
                for nested in nested_lists:
                    prune_list(nested, depth + 1)

    for toc in toc_nodes:
        for list_element in list(toc):
            if list_element.tag in {qname(XHTML_NS, "ol"), qname(XHTML_NS, "ul")}:
                prune_list(list_element, 1)
        if nav_list_depth(toc) > 2:
            raise SystemExit(
                f"Could not reduce EPUB navigation to two levels: {nav_path}"
            )
    return changed, removed_links


def find_ncx_path(package_path: str, package_tree: ET.ElementTree) -> str | None:
    """Find the legacy NCX document referenced by the EPUB package manifest."""
    manifest = package_tree.getroot().find(qname(OPF_NS, "manifest"))
    if manifest is None:
        return None
    for item in manifest.findall(qname(OPF_NS, "item")):
        if item.get("media-type") == "application/x-dtbncx+xml":
            href = item.get("href")
            if href:
                return package_href_path(package_path, href)
    return None


def prune_ncx_to_two_levels(data: bytes, ncx_path: str) -> tuple[bytes, int]:
    """Reduce NCX navigation to parts/books at level 1 and chapters at level 2."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise SystemExit(f"Cannot parse EPUB NCX {ncx_path}: {exc}") from exc
    nav_map = root.find(f".//{qname(NCX_NS, 'navMap')}")
    if nav_map is None:
        raise SystemExit(f"EPUB NCX has no navMap: {ncx_path}")

    removed_points = 0
    nav_point_tag = qname(NCX_NS, "navPoint")
    for level_one in list(nav_map):
        if level_one.tag != nav_point_tag:
            continue
        for level_two in list(level_one):
            if level_two.tag != nav_point_tag:
                continue
            for deeper in list(level_two):
                if deeper.tag == nav_point_tag:
                    removed_points += 1 + len(deeper.findall(f".//{nav_point_tag}"))
                    level_two.remove(deeper)

    retained = list(nav_map.iter(nav_point_tag))
    for order, point in enumerate(retained, start=1):
        point.set("playOrder", str(order))

    actual_depth = 2 if any(
        child.tag == nav_point_tag
        for point in list(nav_map)
        if point.tag == nav_point_tag
        for child in list(point)
    ) else (1 if retained else 0)
    for meta in root.iter(qname(NCX_NS, "meta")):
        if meta.get("name") == "dtb:depth":
            meta.set("content", str(actual_depth))

    ET.register_namespace("", NCX_NS)
    result = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    return result, removed_points


def normalize_navigation(
    archive: zipfile.ZipFile,
    package_path: str,
    package_tree: ET.ElementTree,
    trees: dict[str, ET.ElementTree],
) -> tuple[set[str], dict[str, bytes], int, int]:
    """Normalize EPUB 3 nav and legacy NCX to Kindle's two-level TOC limit."""
    manifest = package_tree.getroot().find(qname(OPF_NS, "manifest"))
    nav_path = None
    if manifest is not None:
        for item in manifest.findall(qname(OPF_NS, "item")):
            if "nav" in item.get("properties", "").split() and item.get("href"):
                nav_path = package_href_path(package_path, item.get("href", ""))
                break
    if nav_path is None or nav_path not in trees:
        raise SystemExit("EPUB 3 navigation document is missing from the content package")

    nav_changed, removed_nav_links = prune_xhtml_toc_to_two_levels(
        trees[nav_path], nav_path
    )
    modified_documents = {nav_path} if nav_changed else set()

    replacements: dict[str, bytes] = {}
    removed_ncx_points = 0
    ncx_path = find_ncx_path(package_path, package_tree)
    if ncx_path is not None:
        try:
            ncx_bytes = archive.read(ncx_path)
        except KeyError as exc:
            raise SystemExit(f"EPUB NCX document is missing: {ncx_path}") from exc
        normalized_ncx, removed_ncx_points = prune_ncx_to_two_levels(
            ncx_bytes, ncx_path
        )
        if removed_ncx_points or normalized_ncx != ncx_bytes:
            replacements[ncx_path] = normalized_ncx

    return modified_documents, replacements, removed_nav_links, removed_ncx_points


def package_document_path(archive: zipfile.ZipFile) -> str:
    """Resolve the package document named by META-INF/container.xml."""
    try:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
    except (KeyError, ET.ParseError) as exc:
        raise SystemExit(f"Cannot read EPUB META-INF/container.xml: {exc}") from exc
    rootfile = container.find(f".//{qname(CONTAINER_NS, 'rootfile')}")
    if rootfile is None or not rootfile.get("full-path"):
        raise SystemExit("EPUB container has no package document rootfile")
    return urllib.parse.unquote(rootfile.get("full-path", ""))


def package_href_path(package_path: str, href: str) -> str:
    """Resolve a package manifest href to an archive member path."""
    parsed = urllib.parse.urlsplit(href)
    if parsed.scheme or parsed.netloc:
        raise SystemExit(f"External URL is not permitted for an EPUB manifest item: {href}")
    return posixpath.normpath(
        posixpath.join(
            posixpath.dirname(package_path), urllib.parse.unquote(parsed.path)
        )
    )


def image_href_path(document_path: str, href: str) -> tuple[str, urllib.parse.SplitResult]:
    """Resolve an XHTML image href while retaining query/fragment components."""
    parsed = urllib.parse.urlsplit(href)
    if parsed.scheme or parsed.netloc:
        return "", parsed
    target = posixpath.normpath(
        posixpath.join(
            posixpath.dirname(document_path), urllib.parse.unquote(parsed.path)
        )
    )
    return target, parsed


def svg_dimension(value: str | None, asset_path: str, attribute: str) -> str:
    """Return a CSS-compatible absolute SVG dimension without changing its size."""
    if not value:
        raise SystemExit(
            f"SVG image has no intrinsic {attribute}: {asset_path}; refusing to guess its layout"
        )
    # The current TeX4ht/dvisvgm output uses physical point dimensions. Accept
    # standard absolute SVG lengths for future toolchain changes as well.
    match = re.fullmatch(
        r"\s*([0-9]+(?:\.[0-9]+)?)(pt|px|pc|in|cm|mm|Q)?\s*", value
    )
    if not match:
        raise SystemExit(
            f"Unsupported SVG {attribute} {value!r} in {asset_path}; expected an absolute length"
        )
    number, unit = match.groups()
    return f"{number}{unit or 'px'}"


def rasterize_svg_assets(
    archive: zipfile.ZipFile,
    package_path: str,
    trees: dict[str, ET.ElementTree],
) -> tuple[
    set[str],
    dict[str, bytes],
    dict[str, zipfile.ZipInfo],
    dict[str, str],
    ET.ElementTree,
    int,
]:
    """Convert package SVG image assets to 4x PNGs for Kindle compatibility.

    KDP's conversion troubleshooting guidance specifies JPEG/PNG input images,
    while its image guidance notes that SVG tags can lead to conversion errors.
    The book's SVGs are TeX4ht-generated math snippets referenced via ordinary
    img elements. Rasterization retains their alt text and intrinsic point
    dimensions while using a 4x output scale to keep the equations legible.
    """
    names = set(archive.namelist())
    package_bytes = archive.read(package_path)
    try:
        package_tree = ET.ElementTree(ET.fromstring(package_bytes))
    except ET.ParseError as exc:
        raise SystemExit(f"Cannot parse EPUB package document {package_path}: {exc}") from exc

    package_root = package_tree.getroot()
    manifest = package_root.find(qname(OPF_NS, "manifest"))
    if manifest is None:
        raise SystemExit("EPUB package document has no manifest")

    svg_items: dict[str, tuple[ET.Element, str]] = {}
    for item in manifest.findall(qname(OPF_NS, "item")):
        href = item.get("href", "")
        media_type = item.get("media-type", "")
        if media_type == "image/svg+xml" or href.lower().endswith(".svg"):
            asset_path = package_href_path(package_path, href)
            if asset_path not in names:
                raise SystemExit(f"SVG manifest resource is missing from EPUB: {asset_path}")
            new_path = posixpath.splitext(asset_path)[0] + ".png"
            if new_path in names:
                raise SystemExit(
                    f"Cannot rasterize SVG because a PNG with the target name already exists: {new_path}"
                )
            svg_items[asset_path] = (item, new_path)

    if not svg_items:
        return set(), {}, {}, {}, package_tree, 0

    converter = shutil.which("rsvg-convert")
    if converter is None:
        raise SystemExit(
            "SVG assets were found, but rsvg-convert is unavailable. "
            "Install the librsvg2-bin package in the EPUB build container."
        )

    png_assets: dict[str, bytes] = {}
    svg_infos: dict[str, zipfile.ZipInfo] = {}
    dimensions: dict[str, tuple[str, str]] = {}

    with tempfile.TemporaryDirectory(prefix="kindle-svg-raster-") as temporary_dir:
        temp_root = Path(temporary_dir)
        for index, (svg_path, (_item, png_path)) in enumerate(svg_items.items()):
            svg_bytes = archive.read(svg_path)
            try:
                svg_root = ET.fromstring(svg_bytes)
            except ET.ParseError as exc:
                raise SystemExit(f"Cannot parse SVG asset {svg_path}: {exc}") from exc
            width = svg_dimension(svg_root.get("width"), svg_path, "width")
            height = svg_dimension(svg_root.get("height"), svg_path, "height")
            source_path = temp_root / f"asset-{index:04d}.svg"
            output_path = temp_root / f"asset-{index:04d}.png"
            source_path.write_bytes(svg_bytes)
            result = subprocess.run(
                [
                    converter,
                    "--format=png",
                    "--zoom=4",
                    f"--output={output_path}",
                    str(source_path),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0 or not output_path.is_file():
                detail = (result.stderr or result.stdout or "unknown librsvg error").strip()
                raise SystemExit(f"Could not rasterize {svg_path}: {detail}")
            png_bytes = output_path.read_bytes()
            if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
                raise SystemExit(f"librsvg did not produce a valid PNG for {svg_path}")
            png_assets[png_path] = png_bytes
            svg_infos[svg_path] = archive.getinfo(svg_path)
            dimensions[svg_path] = (width, height)
            _item.set("href", posixpath.relpath(png_path, posixpath.dirname(package_path)))
            _item.set("media-type", "image/png")

    modified_documents: set[str] = set()
    rewritten_references = 0
    for document_path, tree in trees.items():
        for element in tree.getroot().iter(qname(XHTML_NS, "img")):
            source = element.get("src")
            if not source:
                continue
            target_path, parsed = image_href_path(document_path, source)
            if target_path not in svg_items:
                if parsed.path.lower().endswith(".svg"):
                    raise SystemExit(
                        f"XHTML references an SVG not listed in the package manifest: "
                        f"{document_path}: {source}"
                    )
                continue

            _item, new_path = svg_items[target_path]
            relative_path = posixpath.relpath(new_path, posixpath.dirname(document_path))
            element.set("src", urllib.parse.urlunsplit(parsed._replace(path=relative_path)))
            width, height = dimensions[target_path]
            declarations = [
                declaration.strip()
                for declaration in (element.get("style") or "").split(";")
                if declaration.strip()
            ]
            # Replace any pre-existing dimensions rather than accumulating
            # conflicting declarations. All current TeX4ht SVG img elements
            # have no inline style; this also keeps future builds deterministic.
            declarations = [
                declaration
                for declaration in declarations
                if not declaration.split(":", 1)[0].strip().lower()
                in {"width", "height", "max-width"}
            ]
            declarations.extend(
                [f"width: {width}", f"height: {height}", "max-width: 100%"]
            )
            element.set("style", "; ".join(declarations) + ";")
            modified_documents.add(document_path)
            rewritten_references += 1

    # Any inline SVG or non-img SVG resource reference can still trigger
    # Kindle conversion problems; fail rather than silently emitting one.
    for document_path, tree in trees.items():
        for element in tree.getroot().iter():
            if element.tag == qname("http://www.w3.org/2000/svg", "svg"):
                raise SystemExit(
                    f"Inline SVG remains in XHTML after image normalization: {document_path}"
                )
            for attribute_name, attribute_value in element.attrib.items():
                if attribute_name in {"href", "src"} and attribute_value.lower().split("#", 1)[0].endswith(".svg"):
                    raise SystemExit(
                        f"Unconverted SVG reference remains in {document_path}: {attribute_value}"
                    )

    if rewritten_references != len(svg_items):
        raise SystemExit(
            f"Expected one XHTML img reference per SVG resource, found "
            f"{rewritten_references} references for {len(svg_items)} SVG resources"
        )

    replacement_paths = {old_path: new_path for old_path, (_item, new_path) in svg_items.items()}
    return (
        modified_documents,
        png_assets,
        svg_infos,
        replacement_paths,
        package_tree,
        len(svg_items),
    )

def detach(tree: ET.ElementTree, element: ET.Element) -> None:
    parent = next(
        (candidate for candidate in tree.getroot().iter() if element in list(candidate)), None
    )
    if parent is None:
        raise SystemExit(f"Could not find parent of footnote id {element.get('id')!r}")
    parent.remove(element)
    # Remove now-empty TeX4ht footnotes sections; their class/type wrapper is
    # not useful without children and a fresh destination section is appended.
    if (
        parent.tag == qname(XHTML_NS, "section")
        and "footnotes" in parent.attrib.get("class", "").split()
        and len(parent) == 0
    ):
        grandparent = next(
            (candidate for candidate in tree.getroot().iter() if parent in list(candidate)), None
        )
        if grandparent is not None:
            grandparent.remove(parent)


def destination_footnotes_section(body: ET.Element) -> ET.Element:
    # Reuse the final direct-body footnotes section when present. Existing
    # TeX4ht notes may use one section per note; a consolidated section for
    # relocated notes keeps the addition bounded and predictable.
    for child in reversed(list(body)):
        if (
            child.tag == qname(XHTML_NS, "section")
            and "footnotes" in child.attrib.get("class", "").split()
            and "footnotes" in child.attrib.get(qname(EPUB_NS, "type"), "").split()
        ):
            return child
    section = ET.Element(
        qname(XHTML_NS, "section"),
        {"class": "footnotes", qname(EPUB_NS, "type"): "footnotes"},
    )
    body.append(section)
    return section


def serialize_document(tree: ET.ElementTree, original: bytes) -> bytes:
    """Serialize modified XHTML, preserving the simple HTML doctype if present."""
    doctype_match = re.search(rb"<!DOCTYPE\s+html(?:\s+[^>]*)?>", original[:2048], re.I)
    ET.register_namespace("", XHTML_NS)
    ET.register_namespace("epub", EPUB_NS)
    payload = ET.tostring(
        tree.getroot(), encoding="utf-8", xml_declaration=True, short_empty_elements=True
    )
    if doctype_match:
        declaration_end = payload.find(b"?>")
        insert_at = declaration_end + 2 if declaration_end >= 0 else 0
        payload = payload[:insert_at] + b"\n<!DOCTYPE html>" + payload[insert_at:]
    return payload + b"\n"


def postprocess_epub(epub_path: Path) -> int:
    with zipfile.ZipFile(epub_path, "r") as source:
        names = source.namelist()
        xhtml_paths = package_xhtml_paths(source)
        if not xhtml_paths:
            raise SystemExit("EPUB has no XHTML content documents")

        originals = {name: source.read(name) for name in xhtml_paths}
        trees = {name: parse_document(data, name) for name, data in originals.items()}
        ids_by_doc = {name: element_ids(tree) for name, tree in trees.items()}
        modified_docs, normalized_table_floats = normalize_table_float_wrappers(trees)
        opf_path = package_document_path(source)
        (
            image_modified_docs,
            png_assets,
            svg_infos,
            svg_replacements,
            package_tree,
            rasterized_svg_count,
        ) = rasterize_svg_assets(source, opf_path, trees)
        modified_docs.update(image_modified_docs)
        caption_modified_docs, normalized_table_captions = normalize_table_captions(trees)
        modified_docs.update(caption_modified_docs)
        (
            navigation_modified_docs,
            navigation_replacements,
            removed_nav_links,
            removed_ncx_points,
        ) = normalize_navigation(source, opf_path, package_tree, trees)
        modified_docs.update(navigation_modified_docs)

        # target id -> destination XHTML documents, preserving first-reference
        # order. A single note can safely be copied when multiple XHTML docs
        # reference it; every local href then has a local target.
        destinations: dict[str, OrderedDict[str, None]] = defaultdict(OrderedDict)
        for source_path, tree in trees.items():
            for element in tree.iter():
                if not is_noteref(element):
                    continue
                href = element.attrib.get("href", "")
                target_path, fragment = resolve_href(source_path, href)
                if not fragment or not target_path:
                    continue
                if target_path != source_path:
                    continue
                if fragment in ids_by_doc[source_path]:
                    continue
                matching_docs = [
                    path for path, identifiers in ids_by_doc.items() if fragment in identifiers
                ]
                if len(matching_docs) == 1:
                    destinations[fragment][source_path] = None
                elif len(matching_docs) > 1:
                    raise SystemExit(
                        f"Ambiguous cross-document footnote target {fragment!r}: {matching_docs}"
                    )
                # An absent target is intentionally left for the validator /
                # EPUBCheck to report; this script must not invent footnote text.

        moves = 0
        for fragment, target_docs in destinations.items():
            source_docs = [
                path for path, identifiers in ids_by_doc.items() if fragment in identifiers
            ]
            if len(source_docs) != 1:
                raise SystemExit(
                    f"Footnote target {fragment!r} is not unique across EPUB documents"
                )
            original_path = source_docs[0]
            note = ids_by_doc[original_path][fragment]
            if not is_footnote(note):
                raise SystemExit(
                    f"Cross-split noteref target {fragment!r} is not an epub:type=footnote aside"
                )

            # Relocation is only performed for an aside that is in a TeX4ht
            # footnotes section. This avoids moving unrelated semantic asides.
            parent = next(
                (candidate for candidate in trees[original_path].getroot().iter()
                 if note in list(candidate)),
                None,
            )
            if (
                parent is None
                or parent.tag != qname(XHTML_NS, "section")
                or "footnotes" not in parent.attrib.get("class", "").split()
            ):
                raise SystemExit(
                    f"Footnote {fragment!r} is not inside a TeX4ht footnotes section"
                )

            note_copy = copy.deepcopy(note)
            detach(trees[original_path], note)
            modified_docs.add(original_path)
            moves += 1

            for destination_path in target_docs:
                if fragment in ids_by_doc[destination_path]:
                    raise SystemExit(
                        f"Cannot relocate footnote {fragment!r}: id already exists in {destination_path}"
                    )
                destination_body = body_element(trees[destination_path], destination_path)
                destination_section = destination_footnotes_section(destination_body)
                destination_section.append(copy.deepcopy(note_copy))
                ids_by_doc[destination_path][fragment] = note_copy
                modified_docs.add(destination_path)

        if not any((
            moves,
            normalized_table_floats,
            normalized_table_captions,
            rasterized_svg_count,
            removed_nav_links,
            removed_ncx_points,
            navigation_replacements,
        )):
            print("No Kindle EPUB compatibility normalization was required.")
            return 0

        # Rebuild atomically. Preserve ZIP member order, compression method,
        # timestamps, attributes, and especially the first stored mimetype item.
        with tempfile.NamedTemporaryFile(
            prefix=f".{epub_path.name}.", suffix=".tmp", dir=epub_path.parent, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
        try:
            with zipfile.ZipFile(temporary_path, "w") as target:
                for info in source.infolist():
                    if info.filename in svg_infos:
                        # Replace the SVG entry at its original archive position.
                        png_path = svg_replacements[info.filename]
                        png_info = zipfile.ZipInfo(png_path, date_time=info.date_time)
                        png_info.compress_type = zipfile.ZIP_DEFLATED
                        png_info.external_attr = info.external_attr
                        png_info.create_system = info.create_system
                        png_info.comment = info.comment
                        png_info.extra = b""
                        target.writestr(png_info, png_assets[png_path])
                        continue
                    if info.filename == opf_path:
                        # Keep the package vocabulary as the default namespace,
                        # matching the TeX4ht package document that KDP receives.
                        ET.register_namespace("", OPF_NS)
                        ET.register_namespace("dc", DC_NS)
                        data = ET.tostring(
                            package_tree.getroot(), encoding="utf-8", xml_declaration=True
                        ) + b"\n"
                        ET.register_namespace("", XHTML_NS)
                        ET.register_namespace("epub", EPUB_NS)
                    elif info.filename in navigation_replacements:
                        data = navigation_replacements[info.filename]
                    elif info.filename in modified_docs:
                        data = serialize_document(trees[info.filename], originals[info.filename])
                    else:
                        data = source.read(info.filename)
                    target.writestr(info, data)
            with zipfile.ZipFile(temporary_path, "r") as check:
                if not check.namelist() or check.namelist()[0] != "mimetype":
                    raise SystemExit("Footnote post-processing changed EPUB mimetype order")
                if check.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
                    raise SystemExit("Footnote post-processing compressed the mimetype item")
                if check.testzip() is not None:
                    raise SystemExit("EPUB post-processing produced an invalid ZIP")
                remaining_svg = [name for name in check.namelist() if name.lower().endswith(".svg")]
                if remaining_svg:
                    raise SystemExit(
                        f"SVG resources remain after Kindle normalization: {remaining_svg[:10]}"
                    )
            os.replace(temporary_path, epub_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()

    if moves:
        print(
            f"Relocated {moves} cross-split footnote(s) into their referring XHTML document(s)."
        )
    if normalized_table_floats:
        print(
            f"Normalized {normalized_table_floats} TeX4ht table-float wrapper(s) "
            "to EPUB-safe div containers."
        )
    if normalized_table_captions:
        print(
            f"Moved {normalized_table_captions} HTML table caption(s) into flow-content "
            "blocks immediately before their tables."
        )
    if removed_nav_links:
        print(
            f"Reduced the EPUB 3 TOC to two levels, removing {removed_nav_links} "
            "deep subsection link(s) while retaining part and chapter entries."
        )
    if removed_ncx_points:
        print(
            f"Reduced legacy NCX navigation to two levels, removing {removed_ncx_points} "
            "deep subsection entry/entries while retaining part and chapter entries."
        )
    if rasterized_svg_count:
        print(
            f"Rasterized {rasterized_svg_count} SVG image asset(s) to 4x PNG "
            "for Kindle compatibility; image alt text and intrinsic display sizes preserved."
        )
    return moves


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: postprocess-kindle-epub.py BOOK.epub", file=sys.stderr)
        return 2
    epub_path = Path(sys.argv[1])
    if not epub_path.is_file():
        raise SystemExit(f"EPUB does not exist: {epub_path}")
    postprocess_epub(epub_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
