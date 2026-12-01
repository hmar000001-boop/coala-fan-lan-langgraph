#!/usr/bin/env python3
"""Structural smoke checks for the generated EPUB; EPUBCheck remains authoritative."""
from __future__ import annotations

import posixpath
import sys
import urllib.parse
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

OPF_NS = "http://www.idpf.org/2007/opf"
DC_NS = "http://purl.org/dc/elements/1.1/"
CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"
XHTML_NS = "http://www.w3.org/1999/xhtml"
EPUB_NS = "http://www.idpf.org/2007/ops"
NCX_NS = "http://www.daisy.org/z3986/2005/ncx/"


def resolve_package_href(package_path: str, href: str) -> str:
    """Resolve a manifest href relative to the OPF package document."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(href).path)
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(package_path), path))
    if resolved == ".." or resolved.startswith("../") or resolved.startswith("/"):
        raise SystemExit(f"Unsafe path in EPUB manifest: {href!r}")
    return resolved


def nested_list_depth(element: ET.Element, depth: int = 0) -> int:
    current = depth + 1 if element.tag in {
        f"{{{XHTML_NS}}}ol", f"{{{XHTML_NS}}}ul"
    } else depth
    return max(
        [nested_list_depth(child, current) for child in list(element)] or [current]
    )


def ncx_navigation_depth(element: ET.Element, depth: int = 0) -> int:
    current = depth + 1 if element.tag == f"{{{NCX_NS}}}navPoint" else depth
    return max(
        [ncx_navigation_depth(child, current) for child in list(element)] or [current]
    )


def resolve_content_href(source_path: str, href: str) -> tuple[str, str]:
    """Resolve a local XHTML/NCX href to a package path and fragment."""
    parsed = urllib.parse.urlsplit(href)
    if parsed.scheme or parsed.netloc:
        raise SystemExit(f"External navigation target is not supported: {href}")
    target_path = (
        source_path
        if not parsed.path
        else posixpath.normpath(
            posixpath.join(
                posixpath.dirname(source_path), urllib.parse.unquote(parsed.path)
            )
        )
    )
    if target_path == ".." or target_path.startswith("../") or target_path.startswith("/"):
        raise SystemExit(f"Unsafe navigation target: {href}")
    return target_path, urllib.parse.unquote(parsed.fragment)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: validate-kindle-epub.py BOOK.epub", file=sys.stderr)
        return 2

    epub = Path(sys.argv[1])
    if not epub.is_file() or epub.stat().st_size < 10_000:
        raise SystemExit(f"EPUB missing or implausibly small: {epub}")

    with zipfile.ZipFile(epub) as archive:
        names = archive.namelist()
        if not names or names[0] != "mimetype":
            raise SystemExit("EPUB mimetype must be the first ZIP member")
        mimetype_info = archive.getinfo("mimetype")
        if mimetype_info.compress_type != zipfile.ZIP_STORED:
            raise SystemExit("EPUB mimetype must be stored without compression")
        if archive.read("mimetype") != b"application/epub+zip":
            raise SystemExit("Invalid EPUB mimetype")
        bad_member = archive.testzip()
        if bad_member is not None:
            raise SystemExit(f"Corrupt ZIP member in EPUB: {bad_member}")

        try:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
        except (KeyError, ET.ParseError) as exc:
            raise SystemExit(f"Invalid EPUB container.xml: {exc}") from exc
        rootfile = container.find(
            f"{{{CONTAINER_NS}}}rootfiles/{{{CONTAINER_NS}}}rootfile"
        )
        if rootfile is None or not rootfile.attrib.get("full-path"):
            raise SystemExit("EPUB container has no package document rootfile")
        opf_path = urllib.parse.unquote(rootfile.attrib["full-path"])
        try:
            opf = ET.fromstring(archive.read(opf_path))
        except (KeyError, ET.ParseError) as exc:
            raise SystemExit(f"Invalid EPUB package document {opf_path}: {exc}") from exc

        ns = {"opf": OPF_NS, "dc": DC_NS}
        titles = opf.findall(".//dc:title", ns)
        creators = opf.findall(".//dc:creator", ns)
        languages = opf.findall(".//dc:language", ns)
        if len(titles) != 1 or "Reliable AI Agents" not in (titles[0].text or ""):
            raise SystemExit("Expected one correct book title in EPUB metadata")
        if len(creators) != 1 or "Haythem Aber" not in (creators[0].text or ""):
            raise SystemExit("Expected one correct author in EPUB metadata")
        if len(languages) != 1 or (languages[0].text or "").lower() != "en":
            raise SystemExit("Expected one English language metadata element")

        xhtml = [name for name in names if name.lower().endswith((".xhtml", ".html", ".htm"))]
        if len(xhtml) < 10:
            raise SystemExit(
                f"Expected a multi-chapter EPUB; found only {len(xhtml)} XHTML/HTML documents"
            )
        if len(xhtml) >= 300:
            raise SystemExit(
                f"KDP allows fewer than 300 HTML files; this EPUB contains {len(xhtml)}"
            )
        oversized_xhtml = [
            (name, archive.getinfo(name).file_size)
            for name in xhtml
            if archive.getinfo(name).file_size >= 30 * 1024 * 1024
        ]
        if oversized_xhtml:
            raise SystemExit(
                "KDP requires each HTML file to be smaller than 30 MB: "
                f"{oversized_xhtml[:5]}"
            )
        svg_members = [name for name in names if name.lower().endswith(".svg")]
        if svg_members:
            raise SystemExit(
                "KDP compatibility check found SVG assets; rasterize them to PNG: "
                f"{svg_members[:10]}"
            )

        # EPUB 3 identifies its navigation document by the manifest item's
        # properties="nav" token. Its filename is implementation-defined.
        manifest = opf.find("opf:manifest", ns)
        if manifest is None:
            raise SystemExit("EPUB package document has no manifest")
        nav_path = None
        for item in manifest.findall("opf:item", ns):
            if "nav" in item.attrib.get("properties", "").split():
                href = item.attrib.get("href")
                if href:
                    nav_path = resolve_package_href(opf_path, href)
                    break
        if nav_path is None:
            raise SystemExit('EPUB 3 navigation manifest item (properties="nav") was not found')
        if nav_path not in names:
            raise SystemExit(f"EPUB navigation document is missing: {nav_path}")

        documents: dict[str, ET.Element] = {}
        ids_by_document: dict[str, set[str]] = {}
        for document_path in xhtml:
            try:
                document = ET.fromstring(archive.read(document_path))
            except (KeyError, ET.ParseError) as exc:
                raise SystemExit(
                    f"EPUB content document is not well-formed XHTML: {document_path}: {exc}"
                ) from exc
            documents[document_path] = document

            title = document.find(f".//{{{XHTML_NS}}}head/{{{XHTML_NS}}}title")
            if title is None or not (title.text or "").strip():
                raise SystemExit(
                    f"EPUB XHTML document has an empty or missing title: {document_path}"
                )

            identifiers: set[str] = set()
            parent_map = {
                child: parent
                for parent in document.iter()
                for child in list(parent)
            }
            for image in document.iter(f"{{{XHTML_NS}}}img"):
                source = image.attrib.get("src", "")
                if not source:
                    raise SystemExit(f"EPUB image has no src attribute: {document_path}")
                if "alt" not in image.attrib:
                    raise SystemExit(
                        f"EPUB image has no alt attribute (use alt=\"\" for decorative images): "
                        f"{document_path}: {source}"
                    )
                parsed_source = urllib.parse.urlsplit(source)
                if parsed_source.scheme or parsed_source.netloc:
                    raise SystemExit(
                        f"External image reference is not supported in the Kindle EPUB: "
                        f"{document_path}: {source}"
                    )
                if parsed_source.path.lower().endswith(".svg"):
                    raise SystemExit(
                        f"SVG image remains in the Kindle EPUB; convert it to PNG: "
                        f"{document_path}: {source}"
                    )
                extension = posixpath.splitext(parsed_source.path.lower())[1]
                if extension not in {".png", ".jpg", ".jpeg"}:
                    raise SystemExit(
                        f"Unsupported Kindle image format {extension or '<none>'}: "
                        f"{document_path}: {source}"
                    )
                target_path = (
                    document_path
                    if not parsed_source.path
                    else posixpath.normpath(
                        posixpath.join(
                            posixpath.dirname(document_path),
                            urllib.parse.unquote(parsed_source.path),
                        )
                    )
                )
                if target_path not in names:
                    raise SystemExit(
                        f"Broken image reference in {document_path}: {source} -> {target_path}"
                    )
            for element in document.iter():
                identifier = element.attrib.get("id")
                if identifier:
                    if identifier in identifiers:
                        raise SystemExit(
                            f"Duplicate XHTML id {identifier!r} in {document_path}"
                        )
                    identifiers.add(identifier)
                if element.tag == f"{{{XHTML_NS}}}figcaption":
                    parent = parent_map.get(element)
                    if parent is None or parent.tag != f"{{{XHTML_NS}}}figure":
                        raise SystemExit(
                            f"Orphan XHTML figcaption in {document_path}; expected a figure parent"
                        )
                if element.tag == f"{{{XHTML_NS}}}caption":
                    raise SystemExit(
                        f"Kindle compatibility requires table captions to be flow-content "
                        f"blocks before the table, not HTML caption elements: {document_path}"
                    )
                if element.tag == f"{{{XHTML_NS}}}table":
                    if element.findall(f".//{{{XHTML_NS}}}caption"):
                        raise SystemExit(
                            f"Unsupported HTML caption remains inside a table: {document_path}"
                        )
                    ancestor = parent_map.get(element)
                    # Check all ancestors, rather than only the immediate
                    # parent. TeX4ht's generic figure.float wrapper is not a
                    # valid EPUB container for table floats; the postprocessor
                    # must normalize it to a div before this validation pass.
                    current = ancestor
                    while current is not None:
                        if current.tag == f"{{{XHTML_NS}}}p":
                            raise SystemExit(
                                f"XHTML table is nested inside a paragraph in {document_path}"
                            )
                        if current.tag == f"{{{XHTML_NS}}}figure":
                            raise SystemExit(
                                f"XHTML table is nested inside a figure in {document_path}; "
                                "normalize TeX4ht table-float wrappers to div containers"
                            )
                        current = parent_map.get(current)
            ids_by_document[document_path] = identifiers

        # Validate footnote references specifically. TeX4ht can also emit
        # glossary/index fragment links whose targets are represented by its
        # glossary machinery rather than a same-document XHTML id; EPUBCheck
        # remains authoritative for those non-footnote references.
        for document_path, document in documents.items():
            for element in document.iter():
                if "noteref" not in element.attrib.get(f"{{{EPUB_NS}}}type", "").split():
                    continue
                href = element.attrib.get("href", "")
                parsed = urllib.parse.urlsplit(href)
                if parsed.scheme or parsed.netloc or not parsed.fragment:
                    raise SystemExit(
                        f"EPUB footnote reference has no local fragment target: {document_path}: {href}"
                    )
                target_document = (
                    document_path
                    if not parsed.path
                    else posixpath.normpath(
                        posixpath.join(
                            posixpath.dirname(document_path),
                            urllib.parse.unquote(parsed.path),
                        )
                    )
                )
                target_fragment = urllib.parse.unquote(parsed.fragment)
                if target_document != document_path:
                    raise SystemExit(
                        f"EPUB footnote reference must resolve within its chapter: {document_path}: {href}"
                    )
                if target_fragment not in ids_by_document[document_path]:
                    raise SystemExit(
                        f"Unresolved EPUB footnote reference in {document_path}: {href}"
                    )
                target_element = next(
                    (
                        candidate
                        for candidate in documents[document_path].iter()
                        if candidate.attrib.get("id") == target_fragment
                    ),
                    None,
                )
                if (
                    target_element is None
                    or target_element.tag != f"{{{XHTML_NS}}}aside"
                    or "footnote" not in target_element.attrib.get(f"{{{EPUB_NS}}}type", "").split()
                ):
                    raise SystemExit(
                        f"EPUB noteref target is not an epub:type=footnote aside: {document_path}: {href}"
                    )

        table_count = 0
        for document_path, document in documents.items():
            for table in document.iter(f"{{{XHTML_NS}}}table"):
                table_count += 1
                rows = [element for element in table.iter(f"{{{XHTML_NS}}}tr")]
                cells = [
                    element
                    for element in table.iter()
                    if element.tag in {f"{{{XHTML_NS}}}td", f"{{{XHTML_NS}}}th"}
                ]
                characters = len("".join(table.itertext()))
                # KDP's conversion-troubleshooting guidance sets a stricter
                # hard ceiling of 5 columns and 50 rows. Count the emitted
                # colgroup when present (TeX4ht emits one), and also inspect
                # row cells so malformed/missing colgroups cannot hide columns.
                colgroup_columns = max(
                    (
                        len([child for child in group if child.tag == f"{{{XHTML_NS}}}col"])
                        for group in table.findall(f"{{{XHTML_NS}}}colgroup")
                    ),
                    default=0,
                )
                row_columns = max(
                    (
                        sum(
                            max(1, int(cell.attrib.get("colspan", "1")))
                            for cell in row
                            if cell.tag in {f"{{{XHTML_NS}}}td", f"{{{XHTML_NS}}}th"}
                        )
                        for row in rows
                    ),
                    default=0,
                )
                columns = max(colgroup_columns, row_columns)
                if len(rows) > 50 or columns > 5:
                    raise SystemExit(
                        "KDP conversion guidance limits data tables to 5 columns "
                        "and 50 rows: "
                        f"{document_path}: {len(rows)} rows, {columns} columns"
                    )
                if len(cells) > 1800 or characters > 20_000:
                    raise SystemExit(
                        "KDP does not support extremely large HTML tables "
                        "(more than 1,800 cells or 20,000 characters): "
                        f"{document_path}: {len(rows)} rows, {len(cells)} cells, "
                        f"{characters} characters"
                    )

        nav_document = documents.get(nav_path)
        if nav_document is None:
            try:
                nav_document = ET.fromstring(archive.read(nav_path))
            except ET.ParseError as exc:
                raise SystemExit(
                    f"EPUB navigation document is not well-formed XHTML: {exc}"
                ) from exc
        toc_nodes = [
            element
            for element in nav_document.iter(f"{{{XHTML_NS}}}nav")
            if "toc" in element.attrib.get(f"{{{EPUB_NS}}}type", "").split()
        ]
        if not toc_nodes:
            raise SystemExit(
                f'EPUB navigation document has no XHTML nav element with epub:type="toc": {nav_path}'
            )
        toc_depth = max(nested_list_depth(node) for node in toc_nodes)
        if toc_depth > 2:
            raise SystemExit(
                f"Kindle TOC must have no more than two nested list levels: "
                f"{nav_path} has {toc_depth}"
            )
        for toc in toc_nodes:
            for anchor in toc.iter(f"{{{XHTML_NS}}}a"):
                href = anchor.attrib.get("href", "")
                if not href:
                    raise SystemExit(f"TOC anchor has no href in {nav_path}")
                target_path, fragment = resolve_content_href(nav_path, href)
                if target_path not in documents:
                    raise SystemExit(
                        f"TOC target document is missing: {nav_path}: {href} -> {target_path}"
                    )
                if fragment and fragment not in ids_by_document[target_path]:
                    raise SystemExit(
                        f"Unresolved TOC fragment (Kindle E24010): {nav_path}: {href}"
                    )

        # Kindle still inspects the legacy NCX file when it is present. Amazon
        # documents E24011 for deeply nested NCX navigation, so enforce the
        # same two-level limit there as in the EPUB 3 nav document.
        ncx_path = None
        for item in manifest.findall("opf:item", ns):
            if item.attrib.get("media-type") == "application/x-dtbncx+xml":
                href = item.attrib.get("href")
                if href:
                    ncx_path = resolve_package_href(opf_path, href)
                    break
        ncx_depth = 0
        if ncx_path is not None:
            if ncx_path not in names:
                raise SystemExit(f"EPUB NCX document is missing: {ncx_path}")
            try:
                ncx_document = ET.fromstring(archive.read(ncx_path))
            except ET.ParseError as exc:
                raise SystemExit(f"EPUB NCX is not well-formed XML: {ncx_path}: {exc}") from exc
            nav_map = ncx_document.find(f".//{{{NCX_NS}}}navMap")
            if nav_map is None:
                raise SystemExit(f"EPUB NCX has no navMap: {ncx_path}")
            ncx_depth = ncx_navigation_depth(nav_map)
            if ncx_depth > 2:
                raise SystemExit(
                    f"Kindle NCX navigation must have no more than two levels: "
                    f"{ncx_path} has {ncx_depth} (Amazon conversion error E24011)"
                )
            nav_points = list(nav_map.iter(f"{{{NCX_NS}}}navPoint"))
            play_orders: list[int] = []
            for point in nav_points:
                content = point.find(f"{{{NCX_NS}}}content")
                if content is None or not content.attrib.get("src"):
                    raise SystemExit(f"NCX navPoint has no content target: {ncx_path}")
                target_path, fragment = resolve_content_href(
                    ncx_path, content.attrib["src"]
                )
                if target_path not in documents:
                    raise SystemExit(
                        f"NCX target document is missing: {ncx_path}: {content.attrib['src']}"
                    )
                if fragment and fragment not in ids_by_document[target_path]:
                    raise SystemExit(
                        f"Unresolved NCX fragment (Kindle E24010): "
                        f"{ncx_path}: {content.attrib['src']}"
                    )
                try:
                    play_orders.append(int(point.attrib.get("playOrder", "")))
                except ValueError as exc:
                    raise SystemExit(
                        f"NCX navPoint has missing or invalid playOrder: {ncx_path}"
                    ) from exc
            if play_orders != sorted(set(play_orders)):
                raise SystemExit(
                    f"NCX playOrder values must be unique and increasing: {ncx_path}"
                )
            declared_depth = next(
                (
                    int(meta.attrib["content"])
                    for meta in ncx_document.iter(f"{{{NCX_NS}}}meta")
                    if meta.attrib.get("name") == "dtb:depth"
                    and meta.attrib.get("content", "").isdigit()
                ),
                None,
            )
            if declared_depth is not None and declared_depth != ncx_depth:
                raise SystemExit(
                    f"NCX dtb:depth metadata ({declared_depth}) does not match "
                    f"actual depth ({ncx_depth}): {ncx_path}"
                )

    print(
        f"EPUB and KDP smoke checks passed: {len(xhtml)} XHTML documents "
        f"(<300), all HTML files <30 MB, no SVG assets, "
        f"{sum(1 for document in documents.values() for _ in document.iter(f'{{{XHTML_NS}}}img'))} "
        f"PNG/JPEG images with alt text and valid targets, {table_count} tables within "
        f"KDP table ceilings and no HTML table-caption elements; "
        f"TOC depth {toc_depth}, NCX depth {ncx_depth}; navigation, footnotes, "
        "figure captions, metadata, and ZIP integrity OK."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
