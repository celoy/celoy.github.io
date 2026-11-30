"""Check every external link in the built site (_site/).

- DOI links: checked against the doi.org handle API (is the DOI registered?), because
  publishers often answer 403 to scripts even for valid articles.
- Other http(s) links: GET with a browser-like User-Agent; 2xx/3xx = ok.

Usage (from the repo root, after `bundle exec jekyll build`):
    python3 _migration/check_external_links.py
Exit code 1 if any link fails. Prints a short report.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "_site"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) link-check/1.0"
# CDN assets of the theme and services that refuse scripts by design; not our content.
SKIP = re.compile(
    r"^https?://(cdn\.jsdelivr\.net|unpkg\.com|fonts\.(googleapis|gstatic)\.com"
    r"|cdnjs\.cloudflare\.com|github-stats-extended\.vercel\.app|scholar\.google\.com)"
)
# Links that are known not to resolve yet, with the reason.
KNOWN_PENDING: dict[str, str] = {
    "https://openreview.net/pdf?id=9JAajeK84e": "OpenReview serves a bot challenge to scripts;"
    " checked by hand by Chris (2026-11-30)",
}


def external_links(site: Path) -> dict[str, set[str]]:
    links: dict[str, set[str]] = {}
    for page in site.rglob("*.html"):
        html = page.read_text(encoding="utf-8", errors="ignore")
        for url in re.findall(r'<a\b[^>]*\bhref="(https?://[^"]+)"', html):
            links.setdefault(url, set()).add(str(page.relative_to(site)))
    return links


def check_doi(url: str) -> tuple[bool, str]:
    doi = urllib.parse.unquote(re.sub(r"^https?://(dx\.)?doi\.org/", "", url))
    api = "https://doi.org/api/handles/" + urllib.parse.quote(doi, safe="/")
    try:
        with urllib.request.urlopen(
            urllib.request.Request(api, headers={"User-Agent": UA}), timeout=30
        ) as r:
            code = json.load(r).get("responseCode")
    except urllib.error.HTTPError as exc:
        code = json.load(exc).get("responseCode") if exc.code == 404 else exc.code
    except Exception as exc:  # noqa: BLE001 - report, do not crash
        return False, f"doi api error: {exc}"
    return code == 1, "registered" if code == 1 else f"doi.org responseCode={code}"


def check_http(url: str) -> tuple[bool, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return True, str(r.status)
    except urllib.error.HTTPError as exc:
        return exc.code < 400, str(exc.code)
    except Exception as exc:  # noqa: BLE001 - report, do not crash
        return False, f"error: {exc}"


def check(url: str) -> tuple[str, bool, str]:
    if re.match(r"^https?://(dx\.)?doi\.org/", url):
        ok, msg = check_doi(url)
    else:
        ok, msg = check_http(url)
    return url, ok, msg


def main() -> int:
    links = external_links(SITE)
    todo = sorted(u for u in links if not SKIP.match(u))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(check, todo))
    bad = [(u, m) for u, ok, m in results if not ok and u not in KNOWN_PENDING]
    n_doi = sum(1 for u in todo if "doi.org/" in u)
    print(
        f"external links: {len(links)}  checked: {len(todo)} ({n_doi} DOIs)  skipped: {len(links) - len(todo)}"
    )
    for u, m in bad:
        print(f"FAIL  {m:>12}  {u}  <- {min(links[u])}")
    for u, why in KNOWN_PENDING.items():
        print(f"PENDING  {u}  ({why})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
