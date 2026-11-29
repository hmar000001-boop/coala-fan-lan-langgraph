# KDP gutter correction — physical page parity fix

## Apply this incremental changeset

This ZIP is **incremental**. It is intended for the LaTeX repository after the earlier `KDP_GUTTER_FIX_CURRENT_SOURCE_CHANGESET.zip` has been applied (the state that produced the CI log with 516 raster-margin violations).

Extract this ZIP at the repository root and overwrite the listed modified files. It retains the earlier 1.00-inch inside margin and all existing PDF margin-scanner files; it does not replace or remove them.

Alternatively, from the repository root, review and apply `KDP_GUTTER_PARITY_FIX.patch`:

```bash
git apply --check KDP_GUTTER_PARITY_FIX.patch
git apply KDP_GUTTER_PARITY_FIX.patch
```

## Root cause

The book is two-sided. Its preamble intentionally aliases `\cleardoublepage` to `\clearpage` so chapters do not each start after an automatically inserted blank page. However, `\mainmatter` resets the logical page counter to Arabic page 1. If the front matter ends such that the next physical PDF page is even, the first main-matter page is laid out as logical odd page 1 on a physical verso. The mirrored inner/outer margins are then on the wrong physical sides for the remainder of the book.

This matches the CI pattern: the physical-page scanner identified content about 0.50–0.54 inches from the physical binding edge on alternating sides, beginning at page 14. The KDP previewer screenshot listed pages 14–33. The underlying issue is a page-side mismatch, not hundreds of unrelated chapter defects.

## Exact changes

| File | Change |
|---|---|
| `Tex/preamble.tex` | Retains the prior KDP inside margin of 1.00 inch and loads the new page-alignment helper. |
| `Tex/recto-alignment.tex` | Added. Keeps `\cleardoublepage` aliased to `\clearpage` and defines `\BookStartMainMatterOnRecto`, which inserts one unnumbered blank verso only when the next physical page is even. |
| `Tex/main.tex` | Calls the helper after the table of contents and immediately before `\mainmatter` resets numbering. |
| `scripts/test-mainmatter-parity.sh` | Added. Compiles two regression fixtures (13 and 14 front-matter pages) and verifies the first main-matter page is physical page 15 and logical page 1. If Poppler is available, it also runs the PDF margin scanner on both fixture PDFs. |
| `.github/workflows/build-book.yml` | Runs the parity regression test inside the TeX Live build environment before compiling the complete manuscript. |

No chapter content, illustrations, source QR references, bibliography entries, or application source files are changed.

## Validation performed

- `bash -n scripts/test-mainmatter-parity.sh` — PASS
- `bash -n scripts/quality-checks.sh` — PASS
- `bash scripts/test-mainmatter-parity.sh` — PASS for 13- and 14-page front-matter cases; both start main matter on physical page 15 / logical page 1.
- The PDF raster margin scanner passed all 15 pages in each parity fixture at 72 DPI.
- `python3 scripts/test-pdf-margins.py` — PASS.
- The unaligned reproduction failed at the transition (physical pages 14 and 15); the aligned versions pass.

## Expected effect on the book

If the next page after the real front matter is even, the build will add exactly one blank, unnumbered verso before Part I. The first main-matter page then begins on a physical recto, and mirrored inside/outside margins stay correctly aligned for subsequent pages. If the next page is already odd, no page is added. This avoids adding blank pages before every chapter.

The previous book build was 525 pages, so a single inserted page would result in 526 pages, still below the 550-page KDP hardcover limit. The full manuscript build and KDP Previewer acceptance must still be confirmed by running the repository's GitHub Actions workflow and uploading its new `compiled-pdf` artifact.
