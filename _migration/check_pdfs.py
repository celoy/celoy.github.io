"""Check that local PDFs and the bibliography agree.

- every `pdf = {X.pdf}` in _bibliography/papers.bib exists in assets/pdf/;
- every file in assets/pdf/ is referenced by the bibliography or listed in KEEP.

Usage (from the repo root): python3 _migration/check_pdfs.py   (exit code 1 on any problem)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BIB = REPO / "_bibliography" / "papers.bib"
PDF_DIR = REPO / "assets" / "pdf"

# Files kept on purpose although no bib entry links them (path relative to assets/pdf/).
KEEP: set[str] = {"CV_Eloy.pdf"}  # built by _cv/ (cv.yml), linked from socials and the about page


def linked_pdfs(bib_text: str) -> set[str]:
    """Local PDF names from `pdf = {...}` fields (absolute URLs are skipped)."""
    names = re.findall(r"^\s*pdf\s*=\s*\{([^}]+)\}", bib_text, re.MULTILINE)
    return {n for n in names if not re.match(r"https?://", n)}


def main() -> int:
    linked = linked_pdfs(BIB.read_text(encoding="utf-8"))
    present = {
        p.name for p in PDF_DIR.iterdir() if p.is_file() and p.name != ".DS_Store"
    }
    missing = sorted(linked - present)
    orphans = sorted(present - linked - KEEP)
    print(f"linked: {len(linked)}  present: {len(present)}  kept: {len(KEEP)}")
    for name in missing:
        print(f"MISSING  {name}  (linked in papers.bib, not in assets/pdf/)")
    for name in orphans:
        print(f"ORPHAN   {name}  (in assets/pdf/, not linked, not in KEEP)")
    return 1 if missing or orphans else 0


if __name__ == "__main__":
    sys.exit(main())
