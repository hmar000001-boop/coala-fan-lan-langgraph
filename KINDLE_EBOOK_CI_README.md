# Manual Kindle eBook build (EPUB 3)

This is an independent, manually dispatched GitHub Actions workflow. It does not alter or replace `.github/workflows/build-book.yml`, and it has no `push`, `pull_request`, or tag triggers.

## Run it

1. Push this change to the repository.
2. Open **Actions → Build Kindle eBook (manual)**.
3. Select the branch from the branch selector and choose **Run workflow**.
4. Leave `include_mermaid` enabled for a complete book build. If disabled, the workflow still verifies that every required generated Mermaid PNG already exists; it will fail rather than silently omit diagrams.
5. Download the `kindle-epub3-<run-id>` artifact if it was produced. The workflow run page shows the selected branch and commit.
6. Open the EPUB in Amazon Kindle Previewer and inspect phone, tablet, and Kindle E-reader layouts at several font sizes before uploading to KDP.

## Toolchain

- TeX4ebook / TeX4ht from TeX Live, using XeLaTeX (`-x`) and EPUB 3 (`-f epub3`).
- Biber and makeglossaries/makeindex for the existing reference and backmatter systems.
- W3C EPUBCheck 5.4.0 for EPUB conformance.
- A project-specific TeX4ht configuration and responsive CSS.

## Important status

This is the first automated conversion proof-of-concept, not a declaration that the book is already Kindle-ready. The first run may expose unsupported LaTeX packages/macros or content that needs EPUB-specific treatment. The workflow intentionally leaves the print PDF workflow unchanged and uploads diagnostics on failure. EPUBCheck validates EPUB specification conformance; it does not replace visual review in Kindle Previewer.

The generated EPUB does not embed a separate KDP cover image in this initial proof of concept. Upload the eBook cover separately in KDP unless a future validated EPUB build explicitly embeds it.
