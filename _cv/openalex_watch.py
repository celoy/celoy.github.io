#!/usr/bin/env python3
"""Weekly check: which of my works in OpenAlex are not yet in _bibliography/papers.bib?

Usage (from the repo root):
    python3 _cv/openalex_watch.py               # Markdown report on stdout
    python3 _cv/openalex_watch.py --mark W123…  # record OpenAlex IDs as reviewed (not for the CV)

Read-only for papers.bib: it never edits the bibliography, it only reports.
The report has two parts:
  1. NEW WORKS   in OpenAlex, not in papers.bib (matched by DOI or title), not yet
                 reviewed (see openalex_seen.txt). Each comes with a draft BibTeX entry.
  2. UPDATES     entries of papers.bib that have no DOI, or a note such as "Accepted",
                 for which OpenAlex now lists a published version with a DOI.
Works whose OpenAlex type is never CV material (datasets, supplementary material,
errata, paratext, peer reviews, conference abstracts, Zenodo software deposits) are
recorded as reviewed automatically and listed at the end for information.

Environment (optional): OPENALEX_API_KEY, OPENALEX_MAILTO.
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
BIB = REPO / "_bibliography" / "papers.bib"
SEEN = HERE / "openalex_seen.txt"
AUTHOR = "A5066437409"  # OpenAlex author ID (ORCID 0000-0003-4114-7263)
API = "https://api.openalex.org/works"

AUTO_IGNORE = {
    "dataset", "supplementary-materials", "erratum", "paratext", "peer-review",
    "conference-abstract", "software", "retraction", "grant", "standard",
}
PARTICLES = {"de", "del", "della", "di", "da", "du", "des", "le", "la", "van", "von", "der", "den", "dos"}

sys.path.insert(0, str(HERE))
from bib2tex import parse_bib  # same parser as the CV


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", re.sub(r"[{}]", "", s or ""))
    return re.sub(r"[^a-z0-9]", "", s.encode("ascii", "ignore").decode().lower())


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "celoy-cv-watch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def fetch_works() -> list[dict]:
    params = {
        "filter": f"author.id:{AUTHOR}",
        "per-page": "200",
        "select": "id,doi,display_name,publication_year,type,primary_location,authorships,biblio",
    }
    for env, key in (("OPENALEX_API_KEY", "api_key"), ("OPENALEX_MAILTO", "mailto")):
        if os.environ.get(env):
            params[key] = os.environ[env]
    works, cursor = [], "*"
    while cursor:
        page = get(API + "?" + urllib.parse.urlencode({**params, "cursor": cursor}, safe=":,"))
        works += page["results"]
        cursor = page["meta"].get("next_cursor")
    return works


def short_id(w: dict) -> str:
    return w["id"].rsplit("/", 1)[-1]


def doi_of(w: dict) -> str:
    return (w.get("doi") or "").removeprefix("https://doi.org/").lower()


def venue_of(w: dict) -> str:
    src = (w.get("primary_location") or {}).get("source") or {}
    return src.get("display_name") or ""


def read_seen() -> set[str]:
    if not SEEN.exists():
        return set()
    return {ln.split()[0] for ln in SEEN.read_text().splitlines() if ln.strip() and not ln.startswith("#")}


def mark_seen(works: list[tuple[str, str]]) -> None:
    with SEEN.open("a", encoding="utf-8") as f:
        for wid, label in works:
            f.write(f"{wid}  # {label[:90].rstrip()}\n")


def bib_name(display: str) -> str:
    """'Stéphane Le Dizès' -> 'Le Dizès, S.' (heuristic: check by hand)."""
    parts = display.replace(".", ". ").split()
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in PARTICLES:
        i -= 1
    family, given = " ".join(parts[i:]), parts[:i]
    initials = " ".join("-".join(g[0] + "." for g in p.split("-") if g) for p in given)
    return f"{family}, {initials}".strip(", ")


def draft_bibtex(w: dict, venues: dict[str, tuple[str, str]]) -> str:
    authors = [a.get("raw_author_name") or a["author"]["display_name"] for a in w.get("authorships", [])]
    first = norm(bib_name(authors[0]).split(",")[0]) if authors else "anon"
    word = next((norm(t) for t in (w.get("display_name") or "").split() if len(norm(t)) > 3), "x")
    year = w.get("publication_year") or ""
    journal, abbr = venues.get(venue_of(w), (venue_of(w), "TODO"))
    b = w.get("biblio") or {}
    pages = b.get("first_page") or ""
    if b.get("last_page") and b["last_page"] != pages:
        pages += "--" + b["last_page"]
    etype = "inproceedings" if w.get("type") == "conference-paper" else "article"
    fields = [
        ("abbr", abbr),
        ("title", w.get("display_name") or ""),
        ("author", " and ".join(bib_name(a) for a in authors)),
        ("booktitle" if etype == "inproceedings" else "journal", journal),
        ("volume", b.get("volume")),
        ("number", b.get("issue")),
        ("pages", pages),
        ("year", str(year)),
        ("doi", doi_of(w)),
        ("bibtex_show", "true"),
    ]
    body = ",\n".join(f"  {k:<11} = {{{v}}}" for k, v in fields if v)
    return f"@{etype}{{{first}{year}{word},\n{body}\n}}"


def main(argv: list[str]) -> int:
    if argv[:1] == ["--mark"]:
        mark_seen([(wid, "marked by hand") for wid in argv[1:]])
        print(f"Recorded {len(argv) - 1} work(s) as reviewed in {SEEN.relative_to(REPO)}.")
        return 0

    entries = parse_bib(BIB.read_text(encoding="utf-8"))
    bib_dois = {f["doi"].lower() for _, _, f in entries if f.get("doi")}
    bib_titles = {norm(f.get("title")): k for _, k, f in entries}
    pending = {norm(f.get("title")): k for _, k, f in entries if not f.get("doi") or f.get("note")}

    try:
        works = fetch_works()
    except Exception as exc:  # noqa: BLE001 - network, API change…
        print(f"ERROR: could not query OpenAlex ({exc}).")
        return 2

    # learn "OpenAlex venue name -> (journal abbreviation, abbr)" from the existing bib
    by_doi = {doi_of(w): w for w in works if doi_of(w)}
    venues = {}
    for _, _, f in entries:
        w = by_doi.get(f.get("doi", "").lower())
        if w and venue_of(w) and f.get("journal"):
            venues[venue_of(w)] = (f["journal"], f.get("abbr", "TODO"))

    seen = read_seen()
    new, ignored, updates = [], [], []
    for w in works:
        wid, title = short_id(w), norm(w.get("display_name"))
        if title in pending and doi_of(w) and w.get("type") in ("article", "review", "letter"):
            updates.append((pending[title], w))
        if wid in seen or doi_of(w) in bib_dois or title in bib_titles:
            continue
        (ignored if w.get("type") in AUTO_IGNORE else new).append(w)

    print(f"# OpenAlex check for {AUTHOR}: {len(works)} works, {len(entries)} entries in papers.bib\n")
    if not new and not updates:
        print("Nothing new.")
    if new:
        print(f"## New works not in papers.bib ({len(new)})\n")
        for w in new:
            print(f"### {short_id(w)} -- {w.get('type')} -- {w.get('publication_year')} -- {venue_of(w) or 'no venue'}")
            print(f"{w.get('display_name')}")
            print(f"DOI: {doi_of(w) or '(none)'} -- {w['id']}\n")
            print("```bibtex\n" + draft_bibtex(w, venues) + "\n```\n")
        print("Add the relevant ones to papers.bib; record the others with\n"
              f"`python3 _cv/openalex_watch.py --mark {' '.join(short_id(w) for w in new)}`\n")
    if updates:
        print(f"## Possible updates of existing entries ({len(updates)})\n")
        for key, w in updates:
            b = w.get("biblio") or {}
            print(f"- `{key}`: published version found -- doi = {{{doi_of(w)}}}, "
                  f"volume = {b.get('volume')}, pages = {b.get('first_page')}"
                  f"{'--' + b['last_page'] if b.get('last_page') else ''}, "
                  f"year = {w.get('publication_year')}, journal: {venue_of(w)}")
        print()
    if ignored:
        mark_seen([(short_id(w), f"{w.get('type')}: {w.get('display_name')}") for w in ignored])
        print(f"## Recorded as reviewed automatically ({len(ignored)}, never CV material)\n")
        for w in ignored:
            print(f"- {short_id(w)} {w.get('type')}: {w.get('display_name')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
