# KDP interior gutter fix — current hardcover source

This is a **changes-only** package based on the exact uploaded source archive:

- Baseline archive: `coala-fan-lan-langgraph-Version-Hardcover (1).zip`
- Baseline SHA-256: `4929d1ecf8aafbaba4561858f1f94a243988709c1ace0b173274d4a1a90f779d`
- Page trim retained: 8.25 × 11 inches
- KDP interior setting: no bleed; 525-page source build context

## What changed to address KDP error 2

1. `Tex/preamble.tex`: increase the mirrored inside margin from **0.90in to 1.00in**. This moves the text block 0.10in farther from the binding edge on both odd and even pages, providing a 0.25in buffer above KDP's 0.75in minimum for 501–700 pages.
2. `scripts/check-pdf-margins.py` (new): raster-render every page of the final PDF at 72dpi and check visible content against KDP's no-bleed minimums: 0.75in inside, 0.25in outside, 0.25in top and bottom. It checks the binding edge on the left for odd pages and on the right for even pages, and scans headers/footers as well as body content.
3. `scripts/test-pdf-margins.py` (new): regression tests for valid mirrored pages and deliberate inside/outside/top/bottom intrusions.
4. `scripts/quality-checks.sh`: run the scanner regression tests and all-page PDF margin scan before the workflow uploads the compiled artifact.
5. `.github/workflows/build-book.yml`: ensure Poppler's `pdftoppm` renderer is installed alongside `pdfinfo` and `pdftotext`.

The increased margin is the layout correction. The raster scan is a release guard: if any visible object still intrudes into KDP's required area, CI reports the offending page(s) and stops before uploading a misleadingly validated PDF.

## Files

### Modified

- `.github/workflows/build-book.yml`
- `Tex/preamble.tex`
- `scripts/quality-checks.sh`

### Added

- `scripts/check-pdf-margins.py`
- `scripts/test-pdf-margins.py`

### Deleted

- None

## Apply

**Option A — Git patch (recommended):** from the repository root, run:

```bash
git apply KDP_GUTTER_FIX.patch
```

**Option B — manual overlay:** copy the five included project files into the same paths in your repository, replacing the three modified files and adding the two new scripts. Keep the existing project files not included in this ZIP unchanged.

Then push the changes. The existing GitHub Actions workflow compiles `Tex/Output/book.pdf`, runs the new margin gate, and uploads the `compiled-pdf` artifact only if the checks pass.

## Validation performed for this changeset

- Python syntax compilation: passed.
- Bash syntax check for `scripts/quality-checks.sh`: passed.
- Scanner unit tests: passed (mirrored odd/even inside edges, outside, top and bottom).
- End-to-end PDF raster test at 72dpi: passed for a safe 8.25 × 11-inch two-page PDF.
- Negative end-to-end test: scanner correctly rejected a test page with visible content 0.556in from the inside edge.
- XeLaTeX geometry probe: generated a three-page 8.25 × 11-inch mirrored-layout PDF; scanner passed all three pages.
- Patch applicability: `git apply --check` passed against a fresh extraction of the exact baseline archive; applying the patch reproduced the included changed files byte-for-byte.

## Important verification boundary

The uploaded source archive does **not** contain the final full-book 525-page PDF, so the offending objects on KDP pages 14–33 cannot be identified locally from this snapshot. This changeset makes the source margin safer and adds a CI check that inspects the actual newly compiled PDF. KDP acceptance still needs to be confirmed by uploading the CI artifact to KDP Previewer; the change itself does not claim that Previewer has already accepted it.

Patch SHA-256: `c68e2316ace6e50e852d3ef5621429ce93249b97d372fabaf4fd67411dd6ac3e`
