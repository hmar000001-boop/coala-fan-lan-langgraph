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


def resolve_package_href(package_path: str, href: str) -> str:
    """Resolve a manifest href relative to the OPF package document."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(href).path)
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(package_path), path))
    if resolved == ".." or resolved.startswith("../") or resolved.startswith("/"):
        raise SystemExit(f"Unsafe path in EPUB manifest: {href!r}")
    return resolved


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

        # EPUB 3 identifies its navigation document by the manifest item's
        # properties="nav" token. Its filename is implementation-defined; it
        # is not required to end in nav.xhtml.
        manifest = opf.find("opf:manifest", ns)
        if manifest is None:
            raise SystemExit("EPUB package document has no manifest")
        nav_path = None
        for item in manifest.findall("opf:item", ns):
            if "nav" in item.attrib.get("properties", "").split():
                href = item.attrib.get("href")
                if not href:
                    continue
                nav_path = resolve_package_href(opf_path, href)
                break
        if nav_path is None:
            raise SystemExit('EPUB 3 navigation manifest item (properties="nav") was not found')
        if nav_path not in names:
            raise SystemExit(f"EPUB navigation document is missing: {nav_path}")
        try:
            nav_document = ET.fromstring(archive.read(nav_path))
        except ET.ParseError as exc:
            raise SystemExit(f"EPUB navigation document is not well-formed XHTML: {exc}") from exc
        has_toc = any(
            "toc" in element.attrib.get(f"{{{EPUB_NS}}}type", "").split()
            for element in nav_document.iter(f"{{{XHTML_NS}}}nav")
        )
        if not has_toc:
            raise SystemExit(
                f'EPUB navigation document has no XHTML nav element with epub:type="toc": {nav_path}'
            )

    print(
        f"EPUB structural smoke checks passed: {len(xhtml)} XHTML documents, "
        f"navigation present ({nav_path}), metadata present, ZIP integrity OK."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
