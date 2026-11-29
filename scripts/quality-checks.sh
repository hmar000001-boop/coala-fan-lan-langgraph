#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PDF="${1:?usage: quality-checks.sh PDF_PATH LATEX_LOG_PATH}"
LOG="${2:?usage: quality-checks.sh PDF_PATH LATEX_LOG_PATH}"

fail() {
  printf 'PDF quality check failed: %s\n' "$*" >&2
  exit 1
}

require_file() {
  local path="$1"
  [[ -s "$path" ]] || fail "required file is missing or empty: $path"
}

require_command() {
  local name="$1"
  command -v "$name" >/dev/null 2>&1 || fail "required command not found on the runner: $name (Ubuntu package: poppler-utils)"
}

require_file "$PDF"
require_file "$LOG"
require_command pdfinfo
require_command pdftotext
require_command pdftoppm
require_command grep
require_command awk
require_command tr

INFO_FILE="${PDF%.pdf}.pdfinfo.txt"
TEXT_FILE="${PDF%.pdf}.txt"

pdfinfo "$PDF" > "$INFO_FILE" || fail "pdfinfo could not read $PDF"
pdftotext -layout "$PDF" "$TEXT_FILE" || fail "pdftotext could not extract text from $PDF"
require_file "$INFO_FILE"
require_file "$TEXT_FILE"

PAGE_SIZE_LINE="$(grep -m1 '^Page size:' "$INFO_FILE" || true)"
case "$PAGE_SIZE_LINE" in
  *"594 x 792 pts"*|*"594.0 x 792.0 pts"*) ;;
  *)
    printf 'Observed PDF page size: %s\n' "$PAGE_SIZE_LINE" >&2
    fail 'compiled PDF page size must be KDP hardcover trim 8.25 x 11 inches'
    ;;
esac

TITLE_LINE="$(grep -m1 '^Title:' "$INFO_FILE" || true)"
case "$TITLE_LINE" in
  *"Reliable AI Agents: Architecture and Implementation"*) ;;
  *)
    printf 'Observed PDF metadata:\n%s\n' "$TITLE_LINE" >&2
    fail 'PDF title metadata is missing or does not match the book title'
    ;;
esac

# Normalize line wrapping before checking chapter headings. Extractors may
# place a title on adjacent lines depending on font metrics and page layout.
NORMALIZED_TEXT="$(tr '\n\r\f' '   ' < "$TEXT_FILE" | tr -s ' ')"
for expected in \
  'Why Do Language Agents Need' \
  'The Architecture of CoALA' \
  'Understanding Memory' \
  'Internal Actions' \
  'Retrieval, Reasoning and Learning' \
  'External Actions and Grounding' \
  'Planning: From a Problem to Candidate Actions' \
  'Evaluation and Selection' \
  'Interleaving, Iteration and the Complete CoALA Decision Process' \
  'Why Feature-Level Descriptions Are Not Enough' \
  'The Seven Fields of a Mechanism' \
  'Understanding Activation, Retrieval Latency, and Utility: B1' \
  'Content Competition, Workspace and Broadcast: B3' \
  'Persistent Intentions, Reconsideration and Method Authority: B4' \
  'Uncertainty, Resources, Interruption and Stopping: B6' \
  'The Closed Candidate B5 and GraSP' \
  'How the Mechanisms Work Together' \
  'Engineering Foundations for Request-Driven Enterprise Agentic Systems' \
  'CoALA in Code: Memory, Actions, and Planning' \
  'Memory Selection and Workspace Competition: B1 and B3' \
  'Typed Impasses and Protected Recovery: B2' \
  'Persistent Intention and Resource Governance: B4 and B6' \
  'Composing the Supply-Chain Agent: Graph Orchestration, Persistence, and Simulated Execution'; do
  case "$NORMALIZED_TEXT" in
    *"$expected"*) ;;
    *) fail "compiled PDF does not contain expected chapter heading: $expected" ;;
  esac
done

UNDEFINED_PATTERN='LaTeX Warning: (Reference .* undefined|There were undefined references|Citation .* undefined)|Package biblatex Warning:.*undefined'
if grep -nE "$UNDEFINED_PATTERN" "$LOG"; then
  fail 'undefined LaTeX references or citations were found; inspect the log lines above'
fi

if grep -nE 'LaTeX Error:|Emergency stop\.' "$LOG"; then
  fail 'LaTeX compilation errors were found; inspect the log lines above'
fi

# Overfull boxes remain visible as a review warning, but are not fatal during
# drafting. The final print-readiness review will address them separately.
if grep -nE 'Overfull \\hbox|Overfull \\vbox' "$LOG"; then
  printf '%s\n' 'Review the overfull boxes above before a print-ready release.' >&2
fi

PAGES="$(pdfinfo "$PDF" | awk '/^Pages:/ {print $2}')"
[[ "$PAGES" =~ ^[0-9]+$ ]] || fail 'could not determine the PDF page count'
(( PAGES > 1 )) || fail "PDF has only $PAGES page; expected a compiled book"

KDP_PAGES="$PAGES"
if (( KDP_PAGES % 2 != 0 )); then
  KDP_PAGES=$((KDP_PAGES + 1))
fi
KDP_MAX_PAGES=550
if (( KDP_PAGES > KDP_MAX_PAGES )); then
  fail "KDP hardcover page limit exceeded: PDF has $PAGES pages (KDP counts $KDP_PAGES); maximum is $KDP_MAX_PAGES"
fi

# Keep the scanner's odd/even binding-edge logic covered by fast regression tests.
python3 "$ROOT/scripts/test-pdf-margins.py" || fail 'PDF margin scanner regression tests failed'

# Inspect the actual rendered output on every page. This catches visible text,
# figures, QR codes, shaded boxes, or vector objects intruding into KDP margins.
python3 "$ROOT/scripts/check-pdf-margins.py" "$PDF" --dpi 72 \
  --inside 0.75 --outside 0.25 --top 0.25 --bottom 0.25 \
  || fail 'visible page content violates KDP print margins'

printf 'PDF validation passed: %s physical pages (%s KDP-counted); book metadata, chapter headings, margins, and text extraction verified.\n' "$PAGES" "$KDP_PAGES"
