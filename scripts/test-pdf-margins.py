#!/usr/bin/env python3
"""Small regression tests for KDP PDF margin edge and page-side handling."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("check-pdf-margins.py")
spec = importlib.util.spec_from_file_location("check_pdf_margins", SCRIPT)
if spec is None or spec.loader is None:
    raise RuntimeError(f"cannot import {SCRIPT}")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


def image_with_pixel(width: int, height: int, x: int, y: int):
    pixels = bytearray([255]) * (width * height)
    pixels[y * width + x] = 0
    return module.PgmImage(width, height, 255, bytes(pixels))


def run() -> None:
    dpi = 36
    width, height = round(8.25 * dpi), round(11 * dpi)

    # Correct mirrored layout: content is outside every KDP minimum band.
    for page, x in ((1, 36), (2, width - 36)):
        errors = module.check_page(
            image_with_pixel(width, height, x, 100), page, dpi, 254,
            0.75, 0.25, 0.25, 0.25,
        )
        assert not errors, f"valid page {page} unexpectedly failed: {errors}"

    # Odd page: binding/inside is left. Even page: binding/inside is right.
    odd_inside = module.check_page(
        image_with_pixel(width, height, 20, 100), 1, dpi, 254,
        0.75, 0.25, 0.25, 0.25,
    )
    assert odd_inside and "inside/left" in odd_inside[0], odd_inside

    even_inside = module.check_page(
        image_with_pixel(width, height, width - 20, 100), 2, dpi, 254,
        0.75, 0.25, 0.25, 0.25,
    )
    assert even_inside and "inside/right" in even_inside[0], even_inside

    # Outside, top, and bottom boundary regressions.
    outside = module.check_page(
        image_with_pixel(width, height, width - 5, 100), 1, dpi, 254,
        0.75, 0.25, 0.25, 0.25,
    )
    assert outside and "outside/right" in outside[0], outside

    top = module.check_page(
        image_with_pixel(width, height, 100, 5), 1, dpi, 254,
        0.75, 0.25, 0.25, 0.25,
    )
    assert top and "top margin" in top[0], top

    bottom = module.check_page(
        image_with_pixel(width, height, 100, height - 5), 1, dpi, 254,
        0.75, 0.25, 0.25, 0.25,
    )
    assert bottom and "bottom margin" in bottom[0], bottom

    print("KDP margin scanner unit tests passed: mirrored inside, outside, top and bottom.")


if __name__ == "__main__":
    run()
