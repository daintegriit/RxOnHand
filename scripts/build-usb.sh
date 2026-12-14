#!/bin/bash
# Assemble the submission flash drive.
#
#   ./scripts/build-usb.sh /Volumes/YOUR_DRIVE
#
# Produces RxOnHand-Submission/ on the drive, holding the complete source, the
# binder as PDF, the LaTeX project it is built from, the presentation material,
# and loading instructions at the root where a reader will find them.
#
# Format the drive exFAT before running this, so it mounts on Windows as well
# as macOS.  Disk Utility: Erase, Format exFAT, Scheme GUID Partition Map.

set -euo pipefail

DEST="${1:-}"
if [ -z "$DEST" ]; then
  echo "usage: $0 /Volumes/YOUR_DRIVE" >&2
  echo "       ls /Volumes   to see what is mounted" >&2
  exit 1
fi
[ -d "$DEST" ] || { echo "No such directory: $DEST" >&2; exit 1; }

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$DEST/RxOnHand-Submission"

echo "Building $OUT"
mkdir -p "$OUT"/{source,documents/pdf,documents/word,documents/markdown,documents/latex,presentation}

# --- 1 · the complete source, as git sees it (no .venv, no node_modules) -----
echo "  source ..."
git -C "$REPO" archive --format=tar HEAD | (cd "$OUT/source" && tar xf -)

# --- 2 · the documents ------------------------------------------------------
echo "  documents ..."
# Nothing stale travels. A document is shipped only when it is at least as new
# as the newest Markdown source it is built from; otherwise a reader cannot tell
# which copy is authoritative, and the drive is the one place that must be
# unambiguous.
NEWEST_SRC="$(ls -t "$REPO"/docs/binder/*.md 2>/dev/null | head -1 || true)"
STALE=0
for p in "$REPO"/docs/binder/pdf/*.pdf; do
  [ -e "$p" ] || continue
  if [ -n "$NEWEST_SRC" ] && [ "$p" -ot "$NEWEST_SRC" ]; then
    echo "    skipped (older than its source): $(basename "$p")" >&2
    STALE=1
  else
    cp "$p" "$OUT/documents/pdf/"
  fi
done

cp "$REPO"/docs/binder/*.md             "$OUT/documents/markdown/" 2>/dev/null || true
cp -R "$REPO"/docs/binder/figures       "$OUT/documents/markdown/" 2>/dev/null || true
cp "$REPO"/docs/latex/*.zip             "$OUT/documents/latex/"    2>/dev/null || true

# The Word copy is only shipped when it is at least as new as the binder PDF.
# A stale .docx beside a current PDF is worse than no .docx at all: a reader
# cannot tell which one is authoritative.
STALE_WORD=0
for w in "$REPO"/docs/binder/word/*.docx; do
  [ -e "$w" ] || continue
  if [ -n "$NEWEST_SRC" ] && [ "$w" -ot "$NEWEST_SRC" ]; then
    STALE_WORD=1
  else
    cp "$w" "$OUT/documents/word/"
  fi
done
if [ "$STALE" = "1" ]; then
  echo "    one or more PDFs were left off because they predate the documents." >&2
  echo "    Rebuild them, or remove them from docs/binder/pdf/." >&2
fi
if [ "$STALE_WORD" = "1" ]; then
  rmdir "$OUT/documents/word" 2>/dev/null || true
  echo "    note: the Word copy is older than the binder PDF, so it was left off." >&2
  echo "          Regenerate it, or ship the PDF alone." >&2
fi

# --- 3 · presentation material ----------------------------------------------
echo "  presentation ..."
cp "$REPO"/docs/RxOnHand-Presentation.pptx "$OUT/presentation/" 2>/dev/null || true
cp "$REPO"/docs/DEMO.md                    "$OUT/presentation/" 2>/dev/null || true

# --- 4 · loading instructions, at the root ----------------------------------
cat > "$OUT/READ-ME-FIRST.txt" <<'TXT'
RxOnHand
An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System

CMPT/CSIT 515 Software Engineering & Reliability, Fall 2026
Dr. H. A. Johnson, Montclair State University
Team RxOnHand - Darryl Carpenter, sole member

--------------------------------------------------------------------------
WHAT IS ON THIS DRIVE
--------------------------------------------------------------------------

  source/        The complete source, 16,787 lines across 93 files.
  documents/     pdf/       the whole binder in one file
                 markdown/  the same ten documents as plain text, with figures
                 latex/     the LaTeX project the binder is built from
  presentation/  The slide deck and the demonstration script.

  The binder holds, in order:

      I    Team Organization             VI    User Manual
      II   Requirements Specification    VII   Final Project Evaluation
      III  Use Case Realization          VIII  Demonstration Material
      IV   Design Specification          IX    Source Code Index
      V    Test and Evaluation Plan      X     Core Source Listing

  Document IX indexes every file on this drive with its line count and a
  reading order.  Document X prints the eight modules that carry the logic.

--------------------------------------------------------------------------
LOADING AND RUNNING THE SYSTEM
--------------------------------------------------------------------------

Requires Docker Desktop. Nothing else needs installing.

  1.  Copy the source/ folder somewhere writable.
  2.  Open a terminal in it.
  3.  Run:    make up
  4.  Wait for all four containers to report healthy. It prints:

          RxOnHand is at http://localhost:8080

  5.  Open that address in a browser.

  make logs    follow the output
  make down    stop everything
  make test    run the full suite (262 cases)

SIGNING IN

  The customer lookup at http://localhost:8080/ needs no account.
  The staff console is at http://localhost:8080/staff

  Password for all three accounts:  pharmacy123

      pharmacist@rxonhand.local     Pharmacist
      tech@rxonhand.local           Technician
      manager@rxonhand.local        Administrator

  Use the "Viewing" dropdown at the bottom of the left rail to change branch.

WITHOUT DOCKER

  See Document VI, the User Manual, section 2 - it covers running the API
  and the web interface separately with make api and make web.

--------------------------------------------------------------------------
A NOTE ON THE DATA
--------------------------------------------------------------------------

Every patient, prescription and fill in this system is synthetic, and a
banner on every staff screen says so. The pharmacies, drug products and
acquisition costs shown in real-data mode are drawn from federal public
registries - NPPES, the openFDA National Drug Code directory, the openFDA
enforcement feed and the CMS NADAC file.

This system has not undergone HIPAA compliance work and must not be loaded
with real patient records.

--------------------------------------------------------------------------

Source also at https://github.com/daintegriit/RxOnHand, tagged csit515-final
TXT

# --- 5 · report --------------------------------------------------------------
echo
echo "Done."
du -sh "$OUT"
echo
find "$OUT" -maxdepth 2 -mindepth 1 -not -path '*/source/*' | sed "s|$OUT|  .|" | sort
echo
echo "  source/ holds $(find "$OUT/source" -type f | wc -l | tr -d ' ') files"
