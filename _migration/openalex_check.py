"""Cross-check every DOI in _bibliography/papers.bib against OpenAlex (biblio fields).

Usage (from the repo root):
    python3 _migration/openalex_check.py

Compares volume, issue, pages, year and title with OpenAlex, and prints the disagreements.
Read-only: never modifies papers.bib. Responses cached in _migration/openalex_cache/.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BIB = REPO / "_bibliography" / "papers.bib"
CACHE = Path(__file__).resolve().parent / "openalex_cache"
API = "https://api.openalex.org/works"


def parse_bib(text: str) -> dict[str, dict[str, str]]:
    entries: dict[str, dict[str, str]] = {}
    for m in re.finditer(r"@\w+\{([^,]+),\n(.*?)\n\}", text, re.DOTALL):
        fields = dict(
            re.findall(r"^\s+(\w+)\s*=\s*\{(.*)\},?$", m.group(2), re.MULTILINE)
        )
        entries[m.group(1)] = fields
    return entries


def fetch(dois: list[str]) -> dict[str, dict]:
    CACHE.mkdir(exist_ok=True)
    out: dict[str, dict] = {}
    for i in range(0, len(dois), 40):
        chunk = dois[i : i + 40]
        cache = CACHE / f"batch_{i:03d}.json"
        if cache.exists() and set(json.loads(cache.read_text())["dois"]) == set(chunk):
            results = json.loads(cache.read_text())["results"]
        else:
            params = {
                "filter": "doi:" + "|".join(chunk),
                "select": "doi,title,publication_year,biblio,authorships",
                "per-page": "50",
            }
            url = API + "?" + urllib.parse.urlencode(params, safe=":|/")
            req = urllib.request.Request(
                url, headers={"User-Agent": "openalex-check-migration/1.0"}
            )
            with urllib.request.urlopen(req, timeout=60) as r:
                results = json.load(r)["results"]
            cache.write_text(
                json.dumps(
                    {"dois": chunk, "results": results}, ensure_ascii=False, indent=1
                )
            )
        for w in results:
            out[w["doi"].removeprefix("https://doi.org/").lower()] = w
    return out


def norm(s: str) -> str:
    s = re.sub(r"[{}]", "", s or "")
    return re.sub(
        r"[^a-z0-9]",
        "",
        unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower(),
    )


def compare(key: str, f: dict[str, str], w: dict) -> list[str]:
    b = w.get("biblio") or {}
    oa_pages = b.get("first_page") or ""
    if b.get("last_page") and b["last_page"] != b.get("first_page"):
        oa_pages += "--" + b["last_page"]
    checks = [
        ("volume", f.get("volume", ""), b.get("volume") or ""),
        ("number", f.get("number", ""), (b.get("issue") or "").replace("-", "--")),
        ("pages", f.get("pages", ""), oa_pages),
        ("year", f.get("year", ""), str(w.get("publication_year") or "")),
    ]
    diffs = [
        f"{name}: bib={mine} openalex={theirs}"
        for name, mine, theirs in checks
        if mine and theirs and mine != theirs
    ]
    if norm(f.get("title", "")) != norm(w.get("title", "")):
        diffs.append(f"title: bib={f.get('title')!r} openalex={w.get('title')!r}")
    n_auth = len(f.get("author", "").split(" and "))
    if w.get("authorships") and len(w["authorships"]) != n_auth:
        diffs.append(f"author count: bib={n_auth} openalex={len(w['authorships'])}")
    return diffs


def main() -> int:
    entries = parse_bib(BIB.read_text(encoding="utf-8"))
    with_doi = {k: f for k, f in entries.items() if f.get("doi")}
    works = fetch([f["doi"].lower() for f in with_doi.values()])
    print(f"# OpenAlex check — {len(with_doi)} DOIs, {len(works)} found")
    for key, f in with_doi.items():
        w = works.get(f["doi"].lower())
        if w is None:
            print(f"  - {key}: NOT FOUND in OpenAlex")
            continue
        for d in compare(key, f, w):
            print(f"  - {key}: {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
