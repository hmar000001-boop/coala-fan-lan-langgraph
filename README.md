# KDP four-page overflow correction

## Baseline and evidence

This is an incremental, changes-only patch for the LaTeX project that produced the author's 530-page CI PDF.

- Inspected PDF: `book.pdf`
- PDF SHA-256: `ed97d4bd408d3e88b491184c482a994833afb958b6c0837222704e69c32bb721`
- PDF page size: 594 x 792 pt (8.25 x 11 in)
- Page count: 530
- Source archive available in this conversation: `coala-fan-lan-langgraph-Version-Hardcover (1).zip`
- Source archive SHA-256: `4929d1ecf8aafbaba4561858f1f94a243988709c1ace0b173274d4a1a90f779d`

The four KDP findings were inspected in the rendered PDF and mapped to the LaTeX source:

| KDP PDF page | Printed page | Location | PDF evidence |
|---:|---:|---|---|
| 365 | 351 | Chapter 19, supplier domain description | `SupplierProductCapability` is a single unbreakable inline code token; its extracted word box ends at x=597.6 pt on a 594 pt-wide page. |
| 511 | 497 | Appendix B, local intake smoke entry point | `DurableCognitiveApplicationHost.open` runs to x=595.2 pt, past the 594 pt page edge. |
| 527 | 513 | References, LangGraph repository entry | The full commit URL runs to x=596.0 pt and is clipped at the outside/right edge. |
| 528 | 514 | References, OpenAI Agents SDK entry | The full commit URL runs to x=589.3 pt and intrudes into the right binding/gutter area on this even page. |

These are four content-specific overflow defects. The global 1.00-inch inside margin and recto-alignment correction are not changed by this patch.

## Changes in this patch

1. `Tex/part3/chapter19/chapter.tex`
   - Adds a discretionary break between `SupplierProduct` and `Capability` while preserving the exact printed identifier `SupplierProductCapability`.

2. `Tex/appendices/appendix-b-build-and-configuration.tex`
   - Rephrases the sentence so `open` and `assemble` are separately typeset method names, not joined to the long host class as one overlong token.

3. `Tex/shared-macros.tex`
   - Sets BibLaTeX's `biburlnumpenalty` to 5000. The default penalty discourages breaks inside the long numeric Git commit hashes, so the URLs overflow even though they are valid links.
   - This allows the original full URLs to wrap naturally within the available text width. The complete visible URL, complete commit hash, and original clickable destination are retained. No `.bib` entries or URLs are shortened or modified.

No global page geometry, chapter structure, content claims, or CI quality gate is changed. This patch does not reintroduce the raster margin scanner.

## Apply

Run from the root of the current book repository:

```bash
git apply --check KDP_4_PAGE_OVERFLOW_FIX.patch
git apply KDP_4_PAGE_OVERFLOW_FIX.patch
```

Then run the normal GitHub Actions book build. Download the newly compiled PDF and upload that exact artifact to KDP Print Previewer.

## Validation performed

- Patch changes exactly three LaTeX source files.
- `git apply --check` passed against a fresh extraction of the supplied source archive.
- `git apply --check` also passed against the current working-tree overlay containing the previously applied 1.00-inch gutter and recto-alignment changes.
- A three-page XeLaTeX/Biber print-size probe exercised the revised supplier identifier, revised appendix sentence, and both modified-page bibliography URL layouts.
- The probe produced no overfull hbox/vbox warnings. Target text boxes remained within the configured horizontal text block.
- The full LangGraph and OpenAI repository URLs and complete commit hashes remained visible, split across lines where needed. PyMuPDF confirmed that their PDF link annotations still point to the original full GitHub commit URLs.
- A separate even-side bibliography probe confirmed both URLs remain within the inside/right text boundary.

The local container does not have the exact TeX Gyre OpenType font files used by CI, so these probes use installed substitute fonts. They validate the line-breaking mechanism and hyperlink behavior, but are not a replacement for the complete CI rebuild. KDP acceptance must be confirmed by uploading that new CI PDF.

## Files

- `KDP_4_PAGE_OVERFLOW_FIX.patch` — apply this patch to the project root.
- `README.md` — this explanation and validation record.
- `CHANGE_MANIFEST.csv` — modified-file inventory.
