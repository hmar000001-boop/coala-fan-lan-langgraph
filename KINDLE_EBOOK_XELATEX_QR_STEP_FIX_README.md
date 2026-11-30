# Kindle eBook workflow fix — XeLaTeX QR generation

## Change

Replaces `.github/workflows/build-kindle-ebook.yml`.

The source QR generation script invokes `xelatex`. Previously, the workflow
ran it as a normal `ubuntu-latest` shell step before entering the TeX Live
container, where `xelatex` was unavailable.

The workflow now runs QR generation, TeX4ebook EPUB 3 conversion, and the
EPUB structural smoke check in the same pinned `xu-cheng/texlive-action`
step (`scheme: full`). Mermaid rendering and its validation remain separate
and unchanged.

## Files

- Modified: `.github/workflows/build-kindle-ebook.yml`

## Scope

No print/PDF workflow, book content, TeX source, QR source, EPUB conversion
script, validation script, or dependencies are changed.

## Validation

- Confirmed `scripts/generate-source-qrs.sh` calls `xelatex`.
- Confirmed the QR-generation command is now inside the TeX Live action.
- Confirmed the EPUB build and structural validation remain in that same
  TeX Live environment.
- GitHub Actions execution and EPUBCheck/Kindle Previewer validation still
  need to be run after applying this change.
