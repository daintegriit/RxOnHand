#!/bin/bash
# Assemble the submission flash drive.
#
#   ./scripts/build-usb.sh /Volumes/YOUR_DRIVE
#
# Produces RxOnHand-Submission/ on the drive, holding the complete source, every
# document in both PDF and Word, the presentation material, and loading
# instructions at the root where a reader will find them.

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
mkdir -p "$OUT"/{source,documents/pdf,documents/word,documents/markdown,presentation}

# --- 1 · the complete source, as git sees it (no .venv, no node_modules) -----
echo "  source ..."
git -C "$REPO" archive --format=tar HEAD | (cd "$OUT/source" && tar xf -)

# --- 2 · the documents ------------------------------------------------------
echo "  documents ..."
cp "$REPO"/docs/binder/pdf/*.pdf        "$OUT/documents/pdf/"      2>/dev/null || true
cp "$REPO"/docs/binder/word/*.docx      "$OUT/documents/word/"     2>/dev/null || true
cp "$REPO"/docs/binder/*.md             "$OUT/documents/markdown/" 2>/dev/null || true
cp -R "$REPO"/docs/binder/figures       "$OUT/documents/markdown/" 2>/dev/null || true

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
  documents/     Every document, as PDF, as Word, and as Markdown.
                 RxOnHand-Binder is the whole binder in one file.
  presentation/  The slide deck and the demonstration script.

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
