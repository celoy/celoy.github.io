"""Convert the publication list of the old homepage into BibTeX for al-folio.

Source of truth: /Users/Ch/Sites/Shark4_deploy/index.html (section #publications).
Output: _bibliography/papers.bib (overwritten) and a report on stdout.

Usage (from the repo root):
    python3 _migration/html2bib.py               # parse + write papers.bib + report
    python3 _migration/html2bib.py --crossref    # also cross-check every DOI with Crossref
                                                 # (responses cached in _migration/crossref_cache/)

Crossref is only used to FILL missing issue/page fields and to FLAG discrepancies;
it never overwrites what the old HTML says.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

SOURCE = Path("/Users/Ch/Sites/Shark4_deploy/index.html")
REPO = Path(__file__).resolve().parent.parent
OUT_BIB = REPO / "_bibliography" / "papers.bib"
CACHE = Path(__file__).resolve().parent / "crossref_cache"
EXPECTED_ENTRIES = 62

# Papers newer than the old homepage, added on Chris's request (2026-11-30).
# Metadata checked with Crossref and OpenAlex; complete volume/pages when published.
# Steer'n roll: accepted in J. R. Soc. Interface (embargoed); when online add
#   volume = {23}, pages = {20260521}, doi = {10.1098/rsif.2026.0521} (CHECK: Chris's
#   pasted DOI read "rsif.2026.052", probably truncated) and drop the note.
# PhD thesis: metadata read from the title page of These_Eloy.pdf (defended 24 Jan 2000;
#   advisors S. Le Dizès and P. Le Gal).
EXTRA_BIB = """\
@article{eloy2026soft,
  title       = {Soft mobility theory},
  author      = {Eloy, C.},
  abbr        = {PRF},
  journal     = {Phys. Rev. Fluids},
  year        = {2026},
  doi         = {10.1103/3vh8-bf92},
  pdf         = {PRF2026.pdf},
  selected    = {true},
  bibtex_show = {true}
}

@article{redaelli2026steer,
  title       = {Steer'n roll: a stereoscopic flow-sensing strategy for planktonic prey detection and capture},
  author      = {Redaelli, T. and Kanso, E. and Eloy, C.},
  abbr        = {Interface},
  journal     = {J. R. Soc. Interface},
  year        = {2026},
  note        = {Accepted},
  arxiv       = {2601.20421},
  pdf         = {Interface2026.pdf},
  bibtex_show = {true}
}

@phdthesis{eloy2000instabilite,
  abbr        = {PhD},
  title       = {Instabilité multipolaire de tourbillons},
  author      = {Eloy, C.},
  school      = {Université de la Méditerranée Aix-Marseille II},
  year        = {2000},
  pdf         = {These_Eloy.pdf},
  bibtex_show = {true}
}
"""

STOPWORDS = {"a", "an", "the", "on", "of", "from", "to", "in"}
# Words kept capitalised in titles (braced in BibTeX so styles cannot lowercase them).
PROPER_NOUNS = [
    "Shoot Apical Meristem",
    "Lamb-Oseen",
    "Lighthill",
    "Leonardo",
    "Rankine",
    "Burgers",
    "Reynolds",
    "Strouhal",
    "Chlamydomonas",
    "FSI",
    "PWR",
    "ICARE",
]


@dataclass
class Entry:
    index: int
    section: str  # <h3> heading the entry sits under
    authors: list[tuple[str, str]]  # (last, initials)
    title: str
    venue: str
    is_journal: bool
    year: str
    volume: str = ""
    number: str = ""
    pages: str = ""
    doi: str = ""
    pdf: str = ""  # local file name or absolute URL
    arxiv: str = ""
    key: str = ""
    problems: list[str] = field(default_factory=list)
    filled: dict[str, str] = field(default_factory=dict)  # fields filled from Crossref
    flags: list[str] = field(default_factory=list)  # Crossref discrepancies


# --------------------------------------------------------------------------- parsing


def clean(fragment: str) -> str:
    """Strip tags, decode entities, collapse whitespace."""
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


INITIALS = re.compile(r"^(?:[A-Z][a-z]?\.(?:\s*-\s*|\s*))+$")
LAST_PLUS_INITIALS = re.compile(
    r"^(?P<last>.*?[a-zà-ÿ'’])\s+(?P<ini>(?:[A-Z][a-z]?\.[\s-]*)+)$"
)


def parse_authors(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """'Last, F. M., Last2, G.,' -> [(Last, F. M.), (Last2, G.)], tolerating missing commas."""
    problems: list[str] = []
    tokens = [t.strip() for t in text.split(",") if t.strip()]
    authors: list[tuple[str, str]] = []
    pending: str | None = None
    for tok in tokens:
        if INITIALS.match(tok):
            if pending is None:
                problems.append(f"initials without surname: {tok!r}")
                continue
            authors.append((pending, normalise_initials(tok)))
            pending = None
        elif m := LAST_PLUS_INITIALS.match(tok):
            if pending is not None:
                problems.append(f"surname without initials: {pending!r}")
            authors.append((m["last"], normalise_initials(m["ini"])))
            pending = None
        else:
            if pending is not None:
                problems.append(f"surname without initials: {pending!r}")
            pending = tok
    if pending is not None:
        problems.append(f"surname without initials: {pending!r}")
    return authors, problems


def normalise_initials(ini: str) -> str:
    """'M.A.R.' -> 'M. A. R.', 'J.-B.' kept, 'M. H.' kept."""
    ini = re.sub(r"\s+", " ", ini.strip())
    ini = re.sub(r"\.(?=[A-Z])", ". ", ini)  # M.A.R. -> M. A. R.
    return ini


TAIL = re.compile(
    r"^,?\s*(?P<vol>\d+)\s*(?:\((?P<num>\d+)\))?"
    r"\s*(?:,\s*(?P<pages>[A-Z]?\d+(?:\s*[-–]\s*\d+)?))?"
    r"(?:,\s*\d+\s+pages)?\s*,?$"
)


def parse_li(index: int, section: str, li: str) -> Entry:
    problems: list[str] = []
    title_m = re.search(r"<b>(.*?)</b>", li, re.DOTALL)
    if not title_m:
        raise ValueError(f"entry {index}: no <b> title")
    authors, author_problems = parse_authors(clean(li[: title_m.start()]))
    problems += author_problems
    title = clean(title_m.group(1)).rstrip(".")

    rest = li[title_m.end() :]
    year_m = re.search(r"\((\d{4})\)", rest)
    if not year_m:
        raise ValueError(f"entry {index}: no (YYYY)")
    year = year_m.group(1)
    before_year = rest[: year_m.start()]

    em = re.search(r"<em>(.*?)</em>", before_year, re.DOTALL)
    if em:
        venue = clean(em.group(1)).rstrip(",")
        tail = clean(before_year[em.end() :]).replace("<nobr>", "")
        is_journal = True
    else:
        venue = clean(before_year).rstrip(",")
        tail = ""
        is_journal = False

    e = Entry(
        index, section, authors, title, venue, is_journal, year, problems=problems
    )
    if tail:
        m = TAIL.match(tail)
        if m:
            e.volume = m["vol"] or ""
            e.number = m["num"] or ""
            e.pages = re.sub(r"\s*[-–]\s*", "--", m["pages"] or "")
        else:
            problems.append(f"unparsed volume/pages: {tail!r}")

    # links: download icon and link icon
    for href, icon in re.findall(r'<a href="([^"]+)">\s*<i class="(fi-[a-z]+)"', rest):
        if m := re.match(r"https?://(?:dx\.)?doi\.org/(.+)$", href):
            e.doi = urllib.parse.unquote(m.group(1))
        elif href.startswith("assets/pdf/"):
            e.pdf = href.removeprefix("assets/pdf/")
        elif m := re.match(r"https?://arxiv\.org/abs/(.+)$", href):
            e.arxiv = m.group(1)
        elif icon == "fi-download":
            e.pdf = href  # absolute URL used as is (e.g. OpenReview)
        else:
            problems.append(f"unclassified link: {href}")

    if section.isdigit() and section != year:
        problems.append(f"year {year} differs from section heading {section}")
    return e


def parse_html(path: Path) -> list[Entry]:
    page = path.read_text(encoding="utf-8")
    m = re.search(r'id="publications".*?(?=id="contact")', page, re.DOTALL)
    if not m:
        raise ValueError("no #publications section")
    sec = m.group(0)
    entries: list[Entry] = []
    # walk headings and items in document order
    section = ""
    for tok in re.finditer(r"<h3[^>]*>(.*?)</h3>|<li>(.*?)</li>", sec, re.DOTALL):
        if tok.group(1) is not None:
            section = clean(tok.group(1))
        else:
            entries.append(parse_li(len(entries), section, tok.group(2)))
    return entries


# --------------------------------------------------------------------------- keys & bibtex


def ascii_fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def make_key(e: Entry, word_index: int = 0) -> str:
    last = re.sub(r"[^a-z]", "", ascii_fold(e.authors[0][0]).lower())
    words = [
        w
        for w in re.findall(r"[a-z0-9]+", ascii_fold(e.title).lower())
        if w not in STOPWORDS
    ]
    return f"{last}{e.year}{words[min(word_index, len(words) - 1)]}"


def assign_keys(entries: list[Entry]) -> list[str]:
    """Unique keys; on collision use the next significant title word. Returns collisions seen."""
    seen: dict[str, Entry] = {}
    collisions: list[str] = []
    for e in entries:
        k, i = make_key(e), 0
        while k in seen:
            collisions.append(k)
            i += 1
            k = make_key(e, i)
        e.key = k
        seen[k] = e
    return collisions


def brace_title(title: str) -> str:
    for noun in PROPER_NOUNS:
        title = re.sub(
            rf"(?<![{{\w]){re.escape(noun)}(?![\w}}])", "{" + noun + "}", title
        )
    return title


# Corrections approved by Chris on 2026-11-30 (Crossref and OpenAlex agree on each).
# Years are deliberately NOT changed: the old site gives the issue year.
CORRECTIONS: dict[str, dict[str, str]] = {
    "eloy2024hydrodynamics": {"volume": "233"},
    "safaie2020turning": {"pdf": "PNAS2020.pdf"},  # file existed but was never linked
    "eloy2011optimisation": {"pages": "568--576"},
    "eloy2008aeroelastic": {"pages": "97--106"},
    "gurnis1996free": {
        "title": "Free-surface formulation of mantle convection--II. "
        "Implication for subduction-zone observables"
    },
}
# Shown in the "selected publications" block of the about page (Chris, 2026-11-30).
SELECTED = {"eloy2025flow", "monthiller2022surfing", "loisy2022searching"}
VENUE_FIX = {"C. R. Mecanique": "C. R. Mécanique"}

# Venue badges (al-folio `abbr`), mostly Chris's own PDF file-name prefixes.
ABBR = {
    "J. Fluid Mech.": "JFM",
    "J. Fluids Struct.": "JFS",
    "Phys. Rev. Lett.": "PRL",
    "Phys. Fluids": "PF",
    "Phys. Rev. E": "PRE",
    "Phys. Rev. Fluids": "PRF",
    "Phys. Rev. Res.": "PRR",
    "Proc. Nat. Acad. Sci.": "PNAS",
    "Nat. Commun.": "Nat. Commun.",
    "J. Exp. Biol.": "JEB",
    "Eur. Phys. J. E": "EPJE",
    "Eur. Phys. J. Spec. Top.": "EPJ ST",
    "Europhys. Lett.": "EPL",
    "Soft Matter": "Soft Matter",
    "J. R. Soc. Interface": "Interface",
    "Proc. R. Soc. A.": "PRSA",
    "Phil. Trans. R. Soc. A.": "PTRSA",
    "New Phytol.": "New Phytol.",
    "Bioinspir. Biomim.": "B&B",
    "Nucl. Eng. Des.": "NED",
    "J. Vis.": "J. Vis.",
    "Int. J. Nonlinear Mech.": "IJNLM",
    "Exp. Mech.": "Exp. Mech.",
    "C. R. Mécanique": "CR Méca",
    "Mec. Ind.": "Méc. Ind.",
    "J. Phys. I France": "J. Phys. I",
    "Geophys. J. Int.": "GJI",
    "Seventeenth European Workshop on Reinforcement Learning": "EWRL",
}


def apply_corrections(e: Entry) -> None:
    e.venue = VENUE_FIX.get(e.venue, e.venue)
    for name, value in CORRECTIONS.get(e.key, {}).items():
        setattr(e, name, value)


def to_bibtex(e: Entry) -> str:
    kind = "article" if e.is_journal else "inproceedings"
    fields: list[tuple[str, str]] = [
        ("abbr", ABBR.get(e.venue, "")),
        ("title", brace_title(e.title)),
        ("author", " and ".join(f"{last}, {ini}" for last, ini in e.authors)),
        ("journal" if e.is_journal else "booktitle", e.venue),
        ("volume", e.volume),
        ("number", e.number),
        ("pages", e.pages),
        ("year", e.year),
        ("doi", e.doi),
        ("pdf", e.pdf),
        ("arxiv", e.arxiv),
        ("selected", "true" if e.key in SELECTED else ""),
        ("bibtex_show", "true"),
    ]
    width = max(len(k) for k, v in fields if v)
    body = ",\n".join(f"  {k:<{width}} = {{{v}}}" for k, v in fields if v)
    return f"@{kind}{{{e.key},\n{body}\n}}\n"


# --------------------------------------------------------------------------- crossref


def crossref(doi: str) -> dict | None:
    CACHE.mkdir(exist_ok=True)
    cache = CACHE / (re.sub(r"[^A-Za-z0-9._-]", "_", doi) + ".json")
    if cache.exists():
        return json.loads(cache.read_text())
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    req = urllib.request.Request(url, headers={"User-Agent": "html2bib-migration/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            msg = json.load(r)["message"]
    except Exception as exc:  # noqa: BLE001 - report, never crash the whole run
        print(f"  crossref failed for {doi}: {exc}", file=sys.stderr)
        return None
    cache.write_text(json.dumps(msg, ensure_ascii=False, indent=1))
    return msg


def norm(s: str) -> str:
    return re.sub(
        r"[^a-z0-9]", "", ascii_fold(html.unescape(re.sub(r"<[^>]+>", "", s))).lower()
    )


def check_crossref(e: Entry) -> None:
    msg = crossref(e.doi)
    if msg is None:
        e.flags.append("crossref: no record")
        return
    cr_title = (msg.get("title") or [""])[0]
    cr_vol = msg.get("volume", "")
    cr_num = msg.get("issue", "").replace("-", "--")
    cr_pages = (msg.get("page") or msg.get("article-number") or "").replace("-", "--")
    issued = (msg.get("issued") or {}).get("date-parts", [[None]])[0][0]
    cr_year = str(issued) if issued else ""
    cr_first = ((msg.get("author") or [{}])[0]).get("family", "")
    n_cr_auth = len(msg.get("author") or [])

    if norm(cr_title) != norm(e.title):
        e.flags.append(f"title: html={e.title!r} crossref={cr_title!r}")
    if cr_vol and e.volume and cr_vol != e.volume:
        e.flags.append(f"volume: html={e.volume} crossref={cr_vol}")
    if cr_num and e.number and cr_num != e.number:
        e.flags.append(f"number: html={e.number} crossref={cr_num}")
    if cr_pages and e.pages and cr_pages != e.pages:
        e.flags.append(f"pages: html={e.pages} crossref={cr_pages}")
    if cr_year and cr_year != e.year:
        e.flags.append(f"year: html={e.year} crossref={cr_year}")
    if cr_first and norm(cr_first) != norm(e.authors[0][0]):
        e.flags.append(f"first author: html={e.authors[0][0]} crossref={cr_first}")
    if n_cr_auth and n_cr_auth != len(e.authors):
        e.flags.append(f"author count: html={len(e.authors)} crossref={n_cr_auth}")

    if not e.volume and cr_vol:
        e.volume = e.filled["volume"] = cr_vol
    if not e.number and cr_num:
        e.number = e.filled["number"] = cr_num
    if not e.pages and cr_pages:
        e.pages = e.filled["pages"] = cr_pages


# --------------------------------------------------------------------------- main


def report(entries: list[Entry], collisions: list[str]) -> None:
    def show(label: str, items: list[str]) -> None:
        print(f"\n## {label}: {len(items)}")
        for it in items:
            print("  -", it)

    print(f"# html2bib report — {len(entries)} entries")
    show("without DOI", [f"{e.key} ({e.venue})" for e in entries if not e.doi])
    show("without PDF/arXiv", [e.key for e in entries if not (e.pdf or e.arxiv)])
    show("arXiv instead of PDF", [f"{e.key} -> {e.arxiv}" for e in entries if e.arxiv])
    show(
        "absolute-URL PDF",
        [f"{e.key} -> {e.pdf}" for e in entries if e.pdf.startswith("http")],
    )
    show("non-journal (@inproceedings)", [e.key for e in entries if not e.is_journal])
    show("key collisions resolved", collisions)
    show("missing volume", [e.key for e in entries if e.is_journal and not e.volume])
    show("missing pages", [e.key for e in entries if e.is_journal and not e.pages])
    show("parser problems", [f"{e.key}: {p}" for e in entries for p in e.problems])
    braced = sorted(
        {
            n
            for e in entries
            for n in PROPER_NOUNS
            if "{" + n + "}" in brace_title(e.title)
        }
    )
    show("braced proper nouns", braced)
    if any(e.filled or e.flags for e in entries):
        show(
            "filled from Crossref",
            [f"{e.key}: {e.filled}" for e in entries if e.filled],
        )
        show(
            "Crossref discrepancies (NOT applied)",
            [f"{e.key}: {f}" for e in entries for f in e.flags],
        )


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--crossref", action="store_true", help="cross-check DOIs with Crossref"
    )
    ap.add_argument("--dry-run", action="store_true", help="do not write papers.bib")
    args = ap.parse_args()

    entries = parse_html(SOURCE)
    assert len(entries) == EXPECTED_ENTRIES, (
        f"expected {EXPECTED_ENTRIES} entries, got {len(entries)}"
    )
    collisions = assign_keys(entries)
    if args.crossref:
        for e in entries:
            if e.doi:
                check_crossref(e)
    for e in entries:
        apply_corrections(e)
    missing_abbr = sorted({e.venue for e in entries if e.venue not in ABBR})
    assert not missing_abbr, f"no abbr for {missing_abbr}"

    if not args.dry_run:
        header = (
            "---\n---\n\n"
            "% Generated by _migration/html2bib.py from the old homepage (irphe.fr/~eloy).\n"
            "% Hand edits are fine from now on; the script is a one-off migration tool.\n\n"
        )
        OUT_BIB.write_text(
            header + EXTRA_BIB + "\n" + "\n".join(to_bibtex(e) for e in entries),
            encoding="utf-8",
        )
        print(f"wrote {OUT_BIB.relative_to(REPO)}")
    report(entries, collisions)
    return 0


if __name__ == "__main__":
    sys.exit(main())
