# Kindle eBook EPUB 3 toolchain correction

## Scope

This changeset is exclusively for the reflowable Kindle eBook / EPUB 3 pipeline.
It does not modify the print-book PDF workflow, print layout, or manuscript
chapter text.

## Root causes addressed

1. **TeX4ht CSS parsing:** the existing `\Css{...}` arguments contained raw CSS
   `%` and `#` characters. Those are special to TeX and caused the `\Css`
   argument to run away. The eBook stylesheet is now a normal external CSS file
   added with `\Configure{AddCss}`.
2. **Listings color-marker expansion:** the print `listings` configuration uses
   a colored `postbreak` arrow. TeX4ht expanded that macro through `\colortyp`
   and raised repeated `Missing \endcsname inserted` errors. The eBook config
   overrides `postbreak` only for EPUB conversion; the print styling is untouched.
3. **Incomplete container toolchain:** the prior TeX Live action container had no
   `zip` or `tidy` executables. The workflow now uses the pinned TeX Live action
   v3 with its Debian base, installs `zip`, `tidy`, and `python3`, and checks the
   required commands before QR generation and EPUB conversion.
4. **HTML cleanup:** both TeX4ebook passes now request its documented Tidy
   cleanup option (`-t`).
5. **Incorrect fallback metadata:** TeX4ebook's package document is generated
   from `\Title` and `\Author`; appending replacement metadata created duplicate
   `Unnamed`/`Anonymous` and configured values. The eBook config now sets the
   actual metadata macros so the OPF contains one correct title, author, and
   language.
6. **Validator false negative:** the old smoke check required a file named
   `nav.xhtml`. EPUB 3 identifies its navigation document by the OPF manifest
   `properties="nav"` token; TeX4ebook uses a generated filename. The validator
   now follows that manifest reference and verifies an XHTML `nav` with
   `epub:type="toc"`. It also checks ZIP integrity and the uncompressed first
   `mimetype` entry.

## Files in this changeset

| Status | Repository path |
|---|---|
| Modified | `.github/workflows/build-kindle-ebook.yml` |
| Modified | `Tex/epub/epub.cfg` |
| Added | `Tex/epub/epub.css` |
| Modified | `scripts/build-kindle-epub.sh` |
| Modified | `scripts/validate-kindle-epub.py` |

All files are complete replacements/additions and are stored under their
repository-relative paths.

## Local verification performed

- Parsed the updated GitHub Actions workflow YAML and checked the manual
  dispatch, pinned TeX Live action, Debian base, 2026 TeX Live selection, and
  package-install/preflight commands.
- `bash -n scripts/build-kindle-epub.sh` passed.
- `python3 -m py_compile scripts/validate-kindle-epub.py` passed.
- Ran a full-document TeX4ebook draft conversion in the available local
  environment (TeX Live 2025/dev, TeX4ebook 0.4a). The generated EPUB passed
  the revised structural validator: 35 XHTML documents, correct OPF metadata,
  external CSS included, EPUB 3 navigation declared in the manifest, and ZIP
  integrity good.
- The full local draft log contained no `File ended while scanning use of
  \\Css` or `\\colortyp` errors after these eBook-only changes.

## Limits of local verification

The supplied repository archive did not contain the ignored generated Mermaid
PNGs, and the local environment did not provide `dvisvgm` or HTML Tidy. The
full local TeX4ebook command therefore returned non-zero for missing generated
assets/tools even though it emitted an EPUB that passed the structural smoke
test. This is not equivalent to the GitHub workflow, which renders Mermaid
PNGs before the TeX Live step. The local environment also had TeX4ebook 0.4a,
whereas the supplied CI log reports 0.4d. The Debian `apt-get` installation
step and `-t` Tidy pass were not executable in this network-restricted local
container.

**Still required:** run the manual `Build Kindle eBook` workflow on GitHub,
confirm the package installation and completed EPUB conversion, then review the
artifact with EPUBCheck and Kindle Previewer. This changeset does not claim
those CI/device checks have already passed.

## Apply

Extract the ZIP at the repository root, preserving the included directory
structure, commit the five repository files, and run the manual Kindle eBook
workflow. No print/PDF workflow changes are included.
