# Kindle EPUB 3 conformance correction

## Scope

This changeset is exclusively for the reflowable Kindle eBook / EPUB 3 build.
It does not alter the print/PDF workflow, print layout, or chapter manuscript
text. The EPUB is built from `Tex/main.tex` and is still validated with W3C
EPUBCheck 5.4.0 in GitHub Actions.

## Errors addressed from the 102-error EPUBCheck report

1. **Empty root XHTML `<title>` (1 error).** `\Title` / `\Author` populate the
   package metadata, but the root XHTML document title is separate. The eBook
   configuration now defines `\Configure{TITLE+}{...}`.
2. **Invalid table placement (29 errors).** Both TeX4ebook passes no longer use
   `-t`. That option runs HTML Tidy over the XHTML content, and the affected
   Tidy configuration rewrote TeX4ht's HTML5 figure/table structures into XHTML
   rejected by EPUBCheck. Tidy remains installed for TeX4ebook's separate OPF
   and NCX package-document cleanup; it is simply not run over XHTML content.
3. **Orphaned listing `<figcaption>` elements (68 errors).** TeX4ht's generic
   listing caption hook emitted `figcaption` without a `figure` parent. The
   EPUB-only `listings` configuration now wraps each listing in a `div` and
   renders its caption as `div.listing-caption`. Table and figure captions
   remain unchanged and continue to use `figcaption` inside their `figure`.
4. **Cross-split footnote targets (4 errors).** TeX4ht can flush a chapter's
   final footnote into the next XHTML file while leaving its noteref in the
   original chapter. The new post-processor moves the existing footnote aside
   back into each referring chapter. It preserves the note text, note ID,
   number, and reference; it does not invent or renumber footnotes.

## Repository files in this changeset

| Status | Repository-relative path | Purpose |
|---|---|---|
| Modified | `.github/workflows/build-kindle-ebook.yml` | Clarify that Tidy is retained for OPF/NCX packaging, while XHTML Tidy is disabled |
| Modified | `Tex/epub/epub.cfg` | Set root XHTML title and use valid listing markup |
| Modified | `Tex/epub/epub.css` | Style the eBook-only listing wrapper and caption |
| Modified | `scripts/build-kindle-epub.sh` | Omit the `-t` XHTML Tidy mode in both conversions; run footnote relocation before copying the EPUB |
| Added | `scripts/postprocess-kindle-epub.py` | Repair TeX4ht cross-split footnotes without changing their content |
| Modified | `scripts/validate-kindle-epub.py` | Check every XHTML title, figure captions, table-in-paragraph regressions, and local footnote targets |
| Modified | `KINDLE_EBOOK_EPUB_TOOLCHAIN_CLEAN_FIX_README.md` | Replace the superseded Tidy-based build instructions |

## Validation performed locally

- `bash -n scripts/build-kindle-epub.sh` passed.
- `python3 -m py_compile` passed for the post-processor and validator.
- A minimal TeX4ebook 0.4a fixture generated a nonempty root XHTML title, a
  table caption inside its figure, and a code-listing caption in the new `div`
  wrapper. The generated XHTML files parsed as XML.
- The post-processor was run on the available generated EPUB. It relocated the
  four reported footnotes (`fn19x102`, `fn52x119`, `fn3x355`, `fn4x355`) to the
  chapters that contain their noterefs, preserved ZIP integrity, and retained
  the first, uncompressed `mimetype` member.
- The expanded structural validator passed a 44-document smoke package after
  applying the same title, listing-caption, and footnote corrections.
- The available no-Tidy generated EPUB contained 89 table elements and no table
  nested inside a paragraph; the CI table-rewrite stage is therefore removed
  rather than patched with a local Tidy configuration.

## Verification still required

This environment could not download W3C EPUBCheck 5.4.0 because network access to
GitHub is unavailable. It also has TeX Live 2025 / TeX4ebook 0.4a and lacks
`dvisvgm`, while the GitHub workflow uses TeX Live 2026 / TeX4ebook 0.4d. The
full CI build and EPUBCheck 5.4.0 run have therefore **not** been reproduced
locally. The package addresses all four classes from the supplied report, but
the eBook is not declared green until the next GitHub Actions run reports zero
EPUBCheck errors.

## Apply

Extract the changes-only ZIP at the repository root, preserving the included
paths, commit the updated files, and run **Build Kindle eBook (manual)**. Check
that the build step creates `Tex/Output/reliable-ai-agents.epub`, the structural
validator passes, and W3C EPUBCheck 5.4.0 finishes with zero errors. The EPUB
artifact is not included in this changeset.
