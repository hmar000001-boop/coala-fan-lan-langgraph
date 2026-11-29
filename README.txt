KDP FOUR-PAGE OVERFLOW FIX — ACTUAL REPLACEMENT FILES

This ZIP contains the complete updated LaTeX files, not a Git patch.

HOW TO APPLY
1. Unzip this package into the ROOT of your existing LaTeX book repository.
2. Allow the three files in the Tex/ directory structure to overwrite the existing files.
3. Commit/push the resulting changes using your normal application.
4. Run the full GitHub Actions book build and inspect the generated PDF in KDP Previewer.

FILES INCLUDED
- Tex/part3/chapter19/chapter.tex
- Tex/appendices/appendix-b-build-and-configuration.tex
- Tex/shared-macros.tex

CORRECTIONS
- Adds a discretionary line break within SupplierProductCapability.
- Rephrases the Appendix B sentence and adds a discretionary break in
  DurableCognitiveApplicationHost.
- Lowers biblatex's biburlnumpenalty to permit line breaks inside long numeric
  Git commit URL segments.

The original bibliography file and its full URLs/commit hashes are not changed.
Global page geometry, page parity, CI quality gates, and page count settings are
not changed by this package.

BASELINE
The source archive used to construct these replacement files was
coala-fan-lan-langgraph-Version-Hardcover (1).zip
SHA-256: 4929d1ecf8aafbaba4561858f1f94a243988709c1ace0b173274d4a1a90f779d

This package is an incremental content change. Apply it to the current repository
that already contains your accepted gutter and recto-alignment changes.
A complete CI build and KDP Previewer check are still required.
