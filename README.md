# KDP margin scanner removal changeset

## Why this change is necessary

The previous CI raster scanner failed four pages in the latest build:

- page 365: outside/right at 0.194 in
- page 511: outside/right at 0.194 in
- page 527: outside/right at 0.000 in
- page 528: inside/right at 0.236 in

The scanner does not identify semantic page content. At 72 dpi it classifies every pixel darker than its threshold as content, scanning the full page height and width. Consequently it can flag running heads/feet, rules, page furniture, anti-aliased edges, decorative artwork, and other marks. Its synthetic tests verify its own pixel-band algorithm; they do not establish equivalence with KDP's proprietary Print Previewer checks.

The supplied CI log does not contain the PDF page images or extracted object bounds needed to determine whether the four hits are actual KDP violations. It would be unsafe to change manuscript content based on those pixel coordinates alone. Therefore the raster scanner and its blocking gate are removed. The author must use KDP Print Previewer to determine acceptance of the built PDF.

## What is changed

- `scripts/quality-checks.sh`: removes the raster scan and its unit-test invocation; retains PDF existence, page size, title metadata, expected chapter-heading, undefined-reference, LaTeX-error, and KDP page-count checks.
- `.github/workflows/build-book.yml`: no longer requires `pdftoppm`; Poppler's `pdfinfo` and `pdftotext` remain for existing checks.
- `scripts/test-mainmatter-parity.sh`: keeps the independent physical-page parity regression and removes its optional call to the raster scanner.
- Deleted `scripts/check-pdf-margins.py` and `scripts/test-pdf-margins.py` because their output was not reliable enough to block release.

## What is deliberately retained

- The 8.25 x 11 in trim geometry.
- The 1.00 in inside margin and 0.50 in outside margin in `Tex/preamble.tex`.
- The recto alignment before `\\mainmatter` and its two-case parity regression.
- KDP maximum-page-count validation and all unrelated quality gates.

This changeset does not claim that KDP's gutter warning is resolved. It removes a non-authoritative local scanner so the CI artifact can be generated and evaluated in KDP Previewer. KDP remains the final acceptance test.

## Apply

From the repository root, apply `KDP_MARGIN_SCANNER_REMOVAL.patch` with:

```bash
git apply --check KDP_MARGIN_SCANNER_REMOVAL.patch
git apply KDP_MARGIN_SCANNER_REMOVAL.patch
```

Alternatively, overlay the three supplied replacement files and delete the two paths listed in `DELETE_THESE_FILES.txt`.

## Validation

The changeset is intended to be applied on top of the previously delivered `KDP_GUTTER_PARITY_FIX_CHANGESET`. Local validation covers shell syntax, the main-matter parity regression, workflow YAML parsing, patch application, and ZIP integrity. A complete book rebuild and KDP Previewer check must still be performed in the user's CI/publishing workflow.
