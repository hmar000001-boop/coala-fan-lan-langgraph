#!/usr/bin/env python3
"""Structural smoke checks for the generated EPUB; EPUBCheck remains authoritative."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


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
        if archive.read("mimetype") != b"application/epub+zip":
            raise SystemExit("Invalid EPUB mimetype")
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        rootfile = container.find("{urn:oasis:names:tc:opendocument:xmlns:container}rootfiles/{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
        if rootfile is None:
            raise SystemExit("EPUB container has no rootfile")
        opf_path = rootfile.attrib["full-path"]
        opf = ET.fromstring(archive.read(opf_path))
        ns = {"opf": "http://www.idpf.org/2007/opf", "dc": "http://purl.org/dc/elements/1.1/"}
        title = opf.find(".//dc:title", ns)
        creator = opf.find(".//dc:creator", ns)
        language = opf.find(".//dc:language", ns)
        if title is None or "Reliable AI Agents" not in (title.text or ""):
            raise SystemExit("Expected book title missing from EPUB metadata")
        if creator is None or "Haythem Aber" not in (creator.text or ""):
            raise SystemExit("Expected author missing from EPUB metadata")
        if language is None or (language.text or "").lower() != "en":
            raise SystemExit("Expected English language metadata missing")
        xhtml = [n for n in names if n.lower().endswith((".xhtml", ".html", ".htm"))]
        if len(xhtml) < 10:
            raise SystemExit(f"Expected a multi-chapter EPUB; found only {len(xhtml)} XHTML/HTML documents")
        nav = [n for n in names if n.lower().endswith("nav.xhtml") or n.lower().endswith("nav.html")]
        if not nav:
            raise SystemExit("EPUB 3 navigation document was not found")
        print(f"EPUB structural smoke checks passed: {len(xhtml)} XHTML documents, navigation present, metadata present.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
