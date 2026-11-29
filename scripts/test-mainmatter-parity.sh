#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

command -v xelatex >/dev/null 2>&1 || {
  echo 'main-matter parity test requires xelatex' >&2
  exit 2
}

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

run_case() {
  local front_pages="$1"
  local tex="$TMP_DIR/parity-${front_pages}.tex"
  local log="$TMP_DIR/parity-${front_pages}.log"
  local stdout="$TMP_DIR/parity-${front_pages}.stdout"

  cat > "$tex" <<TEX
\\documentclass[11pt,twoside,openany]{book}
\\usepackage{geometry}
\\geometry{papersize={8.25in,11in},top=.75in,bottom=.65in,inner=1in,outer=.5in,bindingoffset=0in,headheight=15pt,headsep=10pt,twoside}
\\input{Tex/recto-alignment.tex}
\\newcount\\BookTestPhysicalPage
\\BookTestPhysicalPage=0
\\newif\\ifBookTestMainMatter
\\BookTestMainMatterfalse
\\AddToHook{shipout/before}{%
  \\global\\advance\\BookTestPhysicalPage by 1\\relax
  \\ifBookTestMainMatter
    \\typeout{KDP-PARITY-TEST-MAINMATTER-PHYSICAL=\\the\\BookTestPhysicalPage;LOGICAL=\\thepage}%
  \\fi
}
\\begin{document}
\\frontmatter
\\newcount\\BookTestFrontPage
\\BookTestFrontPage=0
\\loop\\ifnum\\BookTestFrontPage<${front_pages}
  \\advance\\BookTestFrontPage by 1
  \\thispagestyle{empty}\\null\\vfill FRONT MATTER TEST PAGE \\the\\BookTestFrontPage\\newpage
\\repeat
\\BookStartMainMatterOnRecto
\\BookTestMainMattertrue
\\mainmatter
\\chapter*{Main matter parity test}
This paragraph is a parity regression fixture, not manuscript content.
\\clearpage
\\end{document}
TEX

  xelatex -halt-on-error -interaction=nonstopmode \
    -output-directory="$TMP_DIR" "$tex" >"$stdout" 2>&1 || {
      cat "$stdout" >&2
      return 1
    }
  log="$TMP_DIR/parity-${front_pages}.log"
  local marker physical logical
  marker="$(grep -m1 'KDP-PARITY-TEST-MAINMATTER-PHYSICAL=' "$log" || true)"
  [[ -n "$marker" ]] || {
    echo "main-matter parity test ($front_pages front pages): no shipout marker found" >&2
    return 1
  }
  physical="$(sed -E 's/.*PHYSICAL=([0-9]+);LOGICAL=.*/\1/' <<<"$marker")"
  logical="$(sed -E 's/.*;LOGICAL=([0-9]+).*/\1/' <<<"$marker")"
  if (( physical % 2 != 1 )) || [[ "$logical" != "1" ]]; then
    echo "main-matter parity test failed for $front_pages front pages: $marker" >&2
    return 1
  fi
  printf 'Main-matter parity passed: %s front pages -> physical page %s, logical page %s.\n' \
    "$front_pages" "$physical" "$logical"

  # In environments with Poppler available, also run the same raster margin
  # validator used against the final book PDF in CI.
  if command -v pdfinfo >/dev/null 2>&1 && command -v pdftoppm >/dev/null 2>&1 \
      && [[ -f scripts/check-pdf-margins.py ]]; then
    python3 scripts/check-pdf-margins.py "$TMP_DIR/parity-${front_pages}.pdf" --dpi 72
  fi
}

# 13 pages require one blank verso; 14 pages already leave a recto next.
run_case 13
run_case 14
