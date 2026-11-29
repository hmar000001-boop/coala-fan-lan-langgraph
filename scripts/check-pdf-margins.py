#!/usr/bin/env python3
"""Check visible PDF content against KDP's no-bleed minimum page margins.

Renders every page in grayscale and checks the rasterized output rather than
trusting LaTeX geometry declarations alone. For this left-to-right, two-sided
book, odd pages have the binding edge on the left and even pages on the right.
"""
from __future__ import annotations

import argparse
import math
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


@dataclass(frozen=True)
class PgmImage:
    width: int
    height: int
    max_value: int
    pixels: bytes


def _pgm_token(stream: BinaryIO) -> bytes:
    """Read one PGM header token, skipping whitespace and comments."""
    token = bytearray()
    while True:
        char = stream.read(1)
        if not char:
            raise ValueError("unexpected end of PGM header")
        if char == b"#":
            stream.readline()
            continue
        if char.isspace():
            continue
        token.extend(char)
        break

    while True:
        char = stream.read(1)
        if not char:
            break
        if char == b"#":
            stream.readline()
            break
        if char.isspace():
            # Treat CRLF as one logical separator after the final PGM token.
            if char == b"\r":
                next_char = stream.read(1)
                if next_char != b"\n" and next_char:
                    stream.seek(-1, 1)
            break
        token.extend(char)
    return bytes(token)


def read_pgm(path: Path) -> PgmImage:
    with path.open("rb") as stream:
        magic = _pgm_token(stream)
        if magic != b"P5":
            raise ValueError(f"{path.name}: expected binary PGM (P5), got {magic!r}")
        width = int(_pgm_token(stream))
        height = int(_pgm_token(stream))
        max_value = int(_pgm_token(stream))
        if width <= 0 or height <= 0:
            raise ValueError(f"{path.name}: invalid raster dimensions {width}x{height}")
        if max_value != 255:
            raise ValueError(f"{path.name}: expected 8-bit PGM maxval 255, got {max_value}")
        pixels = stream.read()

    expected = width * height
    if len(pixels) != expected:
        raise ValueError(
            f"{path.name}: pixel payload has {len(pixels)} bytes; expected {expected}"
        )
    return PgmImage(width, height, max_value, pixels)


def page_number_from_name(path: Path) -> int:
    match = re.search(r"-(\d+)\.pgm$", path.name)
    if not match:
        raise ValueError(f"cannot determine page number from rendered file: {path.name}")
    return int(match.group(1))


def first_dark_pixel(row: bytes, start: int, stop: int, threshold: int) -> int | None:
    for x in range(max(0, start), min(len(row), stop)):
        if row[x] < threshold:
            return x
    return None


def last_dark_pixel(row: bytes, start: int, stop: int, threshold: int) -> int | None:
    for x in range(min(len(row), stop) - 1, max(-1, start - 1), -1):
        if row[x] < threshold:
            return x
    return None


def check_page(
    image: PgmImage,
    page_number: int,
    dpi: int,
    threshold: int,
    inside_in: float,
    outside_in: float,
    top_in: float,
    bottom_in: float,
) -> list[str]:
    width, height = image.width, image.height
    inside_px = math.ceil(inside_in * dpi)
    outside_px = math.ceil(outside_in * dpi)
    top_px = math.ceil(top_in * dpi)
    bottom_px = math.ceil(bottom_in * dpi)

    if width <= inside_px + outside_px or height <= top_px + bottom_px:
        return [f"page {page_number}: raster is too small for configured margin bands"]

    # English LTR book: odd pages are recto (binding left); even are verso.
    odd_page = page_number % 2 == 1
    left_band = inside_px if odd_page else outside_px
    right_band = outside_px if odd_page else inside_px
    errors: list[str] = []

    # Top and bottom margins are tested across the full page width.
    for y in range(top_px):
        row = image.pixels[y * width : (y + 1) * width]
        if first_dark_pixel(row, 0, width, threshold) is not None:
            errors.append(
                f"page {page_number}: visible content enters top margin "
                f"within {top_in:.2f}in of the trim edge"
            )
            break

    if not errors:
        for y in range(height - bottom_px, height):
            row = image.pixels[y * width : (y + 1) * width]
            if first_dark_pixel(row, 0, width, threshold) is not None:
                errors.append(
                    f"page {page_number}: visible content enters bottom margin "
                    f"within {bottom_in:.2f}in of the trim edge"
                )
                break

    # Check both side margins over the entire page height, including headers
    # and footers. This avoids overlooking running matter near the binding.
    if not errors:
        for y in range(height):
            row = image.pixels[y * width : (y + 1) * width]
            x_left = first_dark_pixel(row, 0, left_band, threshold)
            if x_left is not None:
                edge = "inside/left" if odd_page else "outside/left"
                distance = x_left / dpi
                errors.append(
                    f"page {page_number}: visible content enters {edge} margin "
                    f"at {distance:.3f}in from left"
                )
                break
            x_right = last_dark_pixel(row, width - right_band, width, threshold)
            if x_right is not None:
                edge = "outside/right" if odd_page else "inside/right"
                distance = (width - 1 - x_right) / dpi
                errors.append(
                    f"page {page_number}: visible content enters {edge} margin "
                    f"at {distance:.3f}in from right"
                )
                break

    return errors


def parse_pdf_pages(pdf: Path) -> int:
    result = subprocess.run(
        ["pdfinfo", str(pdf)], check=True, capture_output=True, text=True
    )
    match = re.search(r"^Pages:\s+(\d+)\s*$", result.stdout, re.MULTILINE)
    if not match:
        raise RuntimeError("pdfinfo did not report the PDF page count")
    return int(match.group(1))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--dpi", type=int, default=72)
    parser.add_argument(
        "--threshold", type=int, default=254,
        help="grayscale values below this count as visible (default: 254)",
    )
    parser.add_argument("--inside", type=float, default=0.75)
    parser.add_argument("--outside", type=float, default=0.25)
    parser.add_argument("--top", type=float, default=0.25)
    parser.add_argument("--bottom", type=float, default=0.25)
    args = parser.parse_args()

    pdf = args.pdf.resolve()
    if not pdf.is_file() or pdf.stat().st_size == 0:
        print(f"PDF margin check failed: missing or empty PDF: {pdf}", file=sys.stderr)
        return 2
    if args.dpi < 36:
        parser.error("--dpi must be at least 36")
    if not 0 <= args.threshold <= 255:
        parser.error("--threshold must be between 0 and 255")
    for name in ("inside", "outside", "top", "bottom"):
        if getattr(args, name) <= 0:
            parser.error(f"--{name} must be greater than zero")

    for command in ("pdfinfo", "pdftoppm"):
        if shutil.which(command) is None:
            print(
                f"PDF margin check failed: required command not found: {command}",
                file=sys.stderr,
            )
            return 2

    try:
        page_count = parse_pdf_pages(pdf)
        with tempfile.TemporaryDirectory(prefix="kdp-margin-scan-") as temp:
            prefix = Path(temp) / "page"
            subprocess.run(
                ["pdftoppm", "-gray", "-r", str(args.dpi), str(pdf), str(prefix)],
                check=True,
                capture_output=True,
                text=True,
            )
            rendered = sorted(
                Path(temp).glob("page-*.pgm"), key=page_number_from_name
            )
            if len(rendered) != page_count:
                raise RuntimeError(
                    f"pdftoppm rendered {len(rendered)} pages; PDF has {page_count}"
                )

            expected_width = round(8.25 * args.dpi)
            expected_height = round(11.0 * args.dpi)
            failures: list[str] = []
            for rendered_page in rendered:
                number = page_number_from_name(rendered_page)
                image = read_pgm(rendered_page)
                if (
                    abs(image.width - expected_width) > 1
                    or abs(image.height - expected_height) > 1
                ):
                    failures.append(
                        f"page {number}: raster is {image.width}x{image.height}px; "
                        f"expected approximately {expected_width}x{expected_height}px "
                        "for 8.25x11in"
                    )
                    continue
                failures.extend(
                    check_page(
                        image,
                        number,
                        args.dpi,
                        args.threshold,
                        args.inside,
                        args.outside,
                        args.top,
                        args.bottom,
                    )
                )

        if failures:
            print(
                f"PDF margin check failed: {len(failures)} visible-content margin "
                "violation(s).",
                file=sys.stderr,
            )
            for failure in failures[:80]:
                print(f"  - {failure}", file=sys.stderr)
            if len(failures) > 80:
                print(f"  - ... {len(failures) - 80} additional violation(s) omitted", file=sys.stderr)
            return 1

        print(
            f"PDF margin check passed: all {page_count} pages scanned at {args.dpi}dpi; "
            f"inside >= {args.inside:.2f}in and outside/top/bottom >= "
            f"{args.outside:.2f}/{args.top:.2f}/{args.bottom:.2f}in."
        )
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"PDF margin check failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
