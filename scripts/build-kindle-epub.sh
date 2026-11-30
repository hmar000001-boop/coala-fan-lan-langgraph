#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

JOB="reliable-ai-agents-ebook"
OUTPUT_DIR="Tex/Output"
EPUB="$OUTPUT_DIR/reliable-ai-agents.epub"
LOG="$OUTPUT_DIR/ebook-build.log"
mkdir -p "$OUTPUT_DIR"
rm -f "$EPUB" "$JOB.epub" "$JOB.bcf" "$JOB.bbl" "$JOB.run.xml" "$JOB.idx" "$JOB.ind" "$JOB.glo" "$JOB.gls" "$JOB.acn" "$JOB.acr"
rm -rf "$JOB-epub3" "$JOB-epub" "$JOB"-*.4ct "$JOB"-*.4tc

run_tex4ebook() {
  # Do not run HTML Tidy here. Its current HTML5 tag classification rewrites
  # TeX4ht table/figure XHTML into structures rejected by EPUBCheck.
  tex4ebook -x -f epub3 -c Tex/epub/epub.cfg -j "$JOB" "$@" Tex/main.tex
}

{
  echo "TeX4ebook version:"
  tex4ebook --version
  echo "Starting draft pass to create bibliography/glossary control files."
  tex4ebook -m draft -x -f epub3 -c Tex/epub/epub.cfg -j "$JOB" Tex/main.tex

  if [[ -s "$JOB.bcf" ]]; then
    biber "$JOB"
  else
    echo "ERROR: TeX4ebook did not produce $JOB.bcf; Biber cannot be run." >&2
    exit 1
  fi

  if [[ -s "$JOB.glo" ]]; then
    makeglossaries "$JOB"
  fi
  if [[ -s "$JOB.idx" ]]; then
    makeindex -o "$JOB.ind" "$JOB.idx"
  fi

  echo "Starting final EPUB 3 conversion."
  run_tex4ebook

  if [[ ! -s "$JOB.epub" ]]; then
    echo "ERROR: TeX4ebook did not produce $JOB.epub." >&2
    find . -maxdepth 2 -type f \( -name '*.epub' -o -name '*.log' \) -print
    exit 1
  fi
  # TeX4ht's chapter splitting can flush the last footnote of a chapter into
  # the next XHTML document. Relocate those notes to their actual noteref page
  # before validation and before the final artifact is copied.
  python3 scripts/postprocess-kindle-epub.py "$JOB.epub"
  cp "$JOB.epub" "$EPUB"
  echo "Created $EPUB"
} 2>&1 | tee "$LOG"
