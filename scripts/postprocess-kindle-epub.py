#!/usr/bin/env python3
"""Normalize TeX4ht EPUB output without changing the book's text.

TeX4ht can wrap table floats in a generic ``figure`` element that EPUBCheck
rejects, and can flush a chapter's final footnote into the next split XHTML
file. This post-processor converts only table-float wrappers to flow-content
``div`` elements and relocates existing footnote asides to their noteref pages.
It does not rewrite or renumber table content, footnote text, anchors, or links.
"""
from __future__ import annotations

import copy
import os
import posixpath
import re
import sys
import tempfile
import urllib.parse
import zipfile
from collections import OrderedDict, defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

XHTML_NS = "http://www.w3.org/1999/xhtml"
EPUB_NS = "http://www.idpf.org/2007/ops"
CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"

ET.register_namespace("", XHTML_NS)
ET.register_namespace("epub", EPUB_NS)
ET.register_namespace("m", "http://www.w3.org/1998/Math/MathML")
ET.register_namespace("svg", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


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

        if not moves and not normalized_table_floats:
            print("No cross-split footnotes or table-float wrappers required repair.")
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
                    data = (
                        serialize_document(trees[info.filename], originals[info.filename])
                        if info.filename in modified_docs
                        else source.read(info.filename)
                    )
                    target.writestr(info, data)
            with zipfile.ZipFile(temporary_path, "r") as check:
                if not check.namelist() or check.namelist()[0] != "mimetype":
                    raise SystemExit("Footnote post-processing changed EPUB mimetype order")
                if check.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
                    raise SystemExit("Footnote post-processing compressed the mimetype item")
                if check.testzip() is not None:
                    raise SystemExit("Footnote post-processing produced an invalid ZIP")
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
