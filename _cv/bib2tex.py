#!/usr/bin/env python3
"""Write _cv/publications.tex from _bibliography/papers.bib (the bib that feeds the website).

Usage (from anywhere):
    python3 _cv/bib2tex.py

No dependencies beyond the standard library. latexmk runs this automatically
(see _cv/latexmkrc), and so does the GitHub workflow .github/workflows/cv.yml.

Conventions
- @article       -> "Journal articles"         (reverse-numbered, newest first)
- @inproceedings -> "Conference proceedings"   (idem)
- @phdthesis     -> skipped (the thesis is in the Education section of cv.tex)
- My name is set in bold; PhD students and postdocs I supervised (SUPERVISED below)
  are underlined.
- Titles link to the DOI, else to arXiv, else to the PDF hosted on the website.
- A field `cv = {false}` in a bib entry hides it from the CV (but not from the website).
"""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIB = HERE.parent / "_bibliography" / "papers.bib"
OUT = HERE / "publications.tex"
SITE = "https://celoy.github.io"

ME = ("eloy", "c")

# (family name, first initial) of the PhD students and postdocs I supervised.
# Keep in sync with the "Supervision" section of cv.tex.
SUPERVISED = {
    # PhD students
    ("bounthanh", "a"), ("chaturvedi", "v"), ("orjollet-lacomme", "t"), ("orjollet", "t"),
    ("teratsuji", "k"), ("lardy", "m"), ("castro", "d"), ("mecanna", "s"),
    ("morvan", "t"), ("chambon", "a"), ("longo", "l"), ("monthiller", "r"),
    ("redaelli", "t"), ("duran venegas", "e"), ("capanna", "r"), ("gao", "d"),
    ("arbie", "m"), ("yu", "z"), ("paraz", "f"), ("lagrange", "r"), ("souilliez", "c"),
    # postdocs
    ("loisy", "a"), ("erlich", "a"), ("de maleprade", "h"), ("sarno", "s"),
    ("filella", "a"), ("singh", "k"),
}

SECTIONS = [("article", "Journal articles"), ("inproceedings", "Conference proceedings")]


# --------------------------------------------------------------------------- parsing
def _match_brace(s: str, i: int) -> int:
    """Index of the brace closing the one opened at s[i]."""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return j
    raise ValueError("unbalanced braces in papers.bib")


def parse_bib(text: str) -> list[tuple[str, str, dict[str, str]]]:
    entries = []
    head = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")
    pos = 0
    while (m := head.search(text, pos)) is not None:
        etype, key = m.group(1).lower(), m.group(2)
        end = _match_brace(text, text.index("{", m.start()))
        body, pos = text[m.end():end], end + 1
        if etype in ("comment", "string", "preamble"):
            continue
        fields: dict[str, str] = {}
        field = re.compile(r"[\s,]*(\w+)\s*=\s*")
        p = 0
        while (f := field.match(body, p)) is not None and f.end() < len(body):
            name, q = f.group(1).lower(), f.end()
            if body[q] == "{":
                r = _match_brace(body, q)
                value, p = body[q + 1:r], r + 1
            elif body[q] == '"':
                r = body.index('"', q + 1)
                value, p = body[q + 1:r], r + 1
            else:
                v = re.compile(r"[^,\s]+").match(body, q)
                value, p = v.group(0), v.end()
            fields[name] = " ".join(value.split())
        entries.append((etype, key, fields))
    return entries


# --------------------------------------------------------------------------- formatting
def fold(s: str) -> str:
    """Lowercase, strip braces and accents: used only for name matching."""
    s = unicodedata.normalize("NFKD", s.replace("{", "").replace("}", ""))
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


def tex_escape(s: str) -> str:
    """Escape the characters that would break LaTeX, leave existing TeX alone."""
    return re.sub(r"(?<!\\)([&%#_])", r"\\\1", s)


def url_escape(u: str) -> str:
    return u.replace("\\", "").replace("%", r"\%").replace("#", r"\#")


def split_name(name: str) -> tuple[str, str]:
    if "," in name:
        family, given = (x.strip() for x in name.split(",", 1))
    else:
        parts = name.split()
        family, given = parts[-1], " ".join(parts[:-1])
    return family, given


def format_author(name: str) -> str:
    family, given = split_name(name)
    shown = tex_escape(f"{given}~{family}".replace(". ", ".~") if given else family)
    key = (fold(family), fold(given)[:1])
    if key == ME:
        return rf"\textbf{{{shown}}}"
    if key in SUPERVISED:
        return rf"\uline{{{shown}}}"
    return shown


def format_authors(field: str) -> str:
    names = [format_author(n) for n in re.split(r"\s+and\s+", field) if n != "others"]
    if "others" in field.split(" and "):
        return ", ".join(names) + " et al."
    if len(names) <= 2:
        return " and ".join(names)
    return ", ".join(names[:-1]) + ", and " + names[-1]


def link(f: dict[str, str]) -> str | None:
    if f.get("doi"):
        return "https://doi.org/" + f["doi"]
    if f.get("arxiv"):
        return "https://arxiv.org/abs/" + f["arxiv"]
    if f.get("url"):
        return f["url"]
    if f.get("pdf"):
        return f["pdf"] if f["pdf"].startswith("http") else f"{SITE}/assets/pdf/{f['pdf']}"
    return None


def format_entry(etype: str, f: dict[str, str]) -> str:
    title = tex_escape(f.get("title", "").rstrip("."))
    u = link(f)
    title = rf"\pubtitle{{{url_escape(u)}}}{{{title}}}" if u else title
    if etype == "inproceedings":
        venue = rf"in \emph{{{tex_escape(f.get('booktitle', ''))}}}"
    else:
        venue = rf"\emph{{{tex_escape(f.get('journal', ''))}}}"
    if f.get("volume"):
        venue += rf" \textbf{{{f['volume']}}}"
    if f.get("pages"):
        venue += ", " + re.sub(r"(?<=\w)-(?=\w)", "--", f["pages"])
    venue += f" ({f.get('year', '')})"
    if f.get("note"):
        venue += ", " + tex_escape(f["note"][0].lower() + f["note"][1:])
    return f"{format_authors(f.get('author', ''))}, {title}, {venue}."


def main() -> int:
    entries = parse_bib(BIB.read_text(encoding="utf-8"))
    out = [
        "% Generated by _cv/bib2tex.py from _bibliography/papers.bib -- do not edit by hand.",
        "",
    ]
    for etype, heading in SECTIONS:
        items = [f for t, _, f in entries if t == etype and f.get("cv", "true") != "false"]
        if not items:
            continue
        items.sort(key=lambda f: -int(re.sub(r"\D", "", f.get("year", "0")) or 0))  # stable: keeps bib order within a year
        out.append(rf"\pubsection{{{heading}}}{{{len(items)}}}")
        out.append(r"\begin{publist}")
        for n, f in zip(range(len(items), 0, -1), items):
            out.append(rf"  \item[{n}.] {format_entry(etype, f)}")
        out.append(r"\end{publist}")
        out.append("")
    OUT.write_text("\n".join(out), encoding="utf-8")
    counts = {h: sum(1 for t, _, f in entries if t == e) for e, h in SECTIONS}
    print(f"bib2tex: wrote {OUT.relative_to(HERE.parent)} ({counts})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
