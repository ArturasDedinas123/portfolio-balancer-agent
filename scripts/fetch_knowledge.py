"""Offline dev tool: download trusted, REDISTRIBUTABLE educational sources into
`data/knowledge/sourced/` for the RAG knowledge base. NOT an app dependency.

Why these sources (the repo is public, so licensing is the filter):
  - Wikipedia articles  -> CC BY-SA 4.0 (reuse + adapt WITH attribution + share-alike).
  - SEC / investor.gov  -> U.S. government work, public domain (17 U.S.C. 105).

Both are fetched via official endpoints (MediaWiki API / plain HTTP), not ad-hoc
scraping of a ToS-restricted site. Each file gets an attribution header, and a
manifest is printed for `data/knowledge_sources.md`.

Run:  uv run python scripts/fetch_knowledge.py
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "knowledge" / "sourced"
UA = {"User-Agent": "portfolio-balancer/0.2 (https://github.com/ArturasDedinas123/portfolio-balancer-agent)"}
TODAY = datetime.date.today().isoformat()

# slug -> Wikipedia title (redirects resolved by the API)
WIKIPEDIA = {
    "wikipedia_ucits": "UCITS",
    "wikipedia_modern_portfolio_theory": "Modern portfolio theory",
    "wikipedia_diversification_finance": "Diversification (finance)",
    "wikipedia_sharpe_ratio": "Sharpe ratio",
    "wikipedia_tracking_error": "Tracking error",
}

# slug -> (title, investor.gov URL)
SEC = {
    "sec_exchange_traded_funds": (
        "Exchange-Traded Funds (ETFs)",
        "https://www.investor.gov/introduction-investing/investing-basics/"
        "investment-products/mutual-funds-and-exchange-traded-2",
    ),
    "sec_index_funds": (
        "Index Funds",
        "https://www.investor.gov/introduction-investing/investing-basics/"
        "investment-products/mutual-funds-and-exchange-traded-4",
    ),
    "sec_asset_allocation_diversification_rebalancing": (
        "Beginners' Guide to Asset Allocation, Diversification, and Rebalancing",
        "https://www.investor.gov/additional-resources/general-resources/"
        "publications-research/info-sheets/beginners-guide-asset",
    ),
}

# trailing Wikipedia sections that are navigation/citations, not content
_TRAILING = ("See also", "References", "External links", "Further reading", "Notes")


def _collapse(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


def _trim_trailing(text: str) -> str:
    """Drop everything from the first standalone trailing-section heading onward."""
    cut = len(text)
    for heading in _TRAILING:
        m = re.search(rf"(?m)^{re.escape(heading)}\s*$", text)
        if m:
            cut = min(cut, m.start())
    return text[:cut].rstrip()


WIKI_TMPL = """<!-- source: {url}
license: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)
retrieved: {date} -->

> Source: [Wikipedia — {title}]({url}) · License: **CC BY-SA 4.0** · Retrieved: {date}.
> Plain-text extract, adapted under CC BY-SA 4.0. Educational concepts only.

# {title}

{body}
"""

SEC_TMPL = """<!-- source: {url}
license: U.S. government work, public domain (17 U.S.C. 105)
retrieved: {date} -->

> Source: [SEC Investor.gov — {title}]({url}) · License: **Public domain** (U.S. government work) · Retrieved: {date}.

# {title}

{body}
"""


def fetch_wikipedia(title: str) -> tuple[str, str, str]:
    r = requests.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "format": "json",
            "action": "query",
            "prop": "extracts",
            "explaintext": 1,
            "redirects": 1,
            "titles": title,
        },
        headers=UA,
        timeout=30,
    )
    r.raise_for_status()
    page = next(iter(r.json()["query"]["pages"].values()))
    resolved = page["title"]
    url = "https://en.wikipedia.org/wiki/" + resolved.replace(" ", "_")
    return resolved, url, _collapse(_trim_trailing(page.get("extract", "")))


def fetch_sec(url: str) -> str:
    from bs4 import BeautifulSoup

    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "form", "noscript"]):
        tag.decompose()
    main = (
        soup.find("main")
        or soup.find("article")
        or soup.select_one('[role="main"]')
        or soup.body
    )
    if not main:
        return ""
    # Extract block elements so inline <strong>/<a> labels stay on their own line's
    # text (get_text(" ")) instead of being split by a bare "\n" separator.
    blocks, seen = [], set()
    for el in main.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        txt = el.get_text(" ", strip=True)
        if txt and txt not in seen:
            seen.add(txt)
            blocks.append(txt)
    return _collapse("\n\n".join(blocks))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest: list[tuple[str, str, str, str]] = []  # file, title, license, url

    for slug, title in WIKIPEDIA.items():
        resolved, url, body = fetch_wikipedia(title)
        if not body:
            print(f"WARN: empty extract for {title}")
            continue
        (OUT / f"{slug}.md").write_text(
            WIKI_TMPL.format(url=url, title=resolved, date=TODAY, body=body),
            encoding="utf-8",
        )
        manifest.append((f"sourced/{slug}.md", resolved, "CC BY-SA 4.0", url))
        print(f"wiki  {slug}.md  {len(body):>6} chars  ({resolved})")

    for slug, (title, url) in SEC.items():
        body = fetch_sec(url)
        if not body:
            print(f"WARN: empty page for {url}")
            continue
        (OUT / f"{slug}.md").write_text(
            SEC_TMPL.format(url=url, title=title, date=TODAY, body=body),
            encoding="utf-8",
        )
        manifest.append((f"sourced/{slug}.md", title, "Public domain (U.S. gov)", url))
        print(f"sec   {slug}.md  {len(body):>6} chars")

    print(f"\nWrote {len(manifest)} sourced docs to {OUT}\n")
    print("Manifest (for data/knowledge_sources.md):")
    for f, title, lic, url in manifest:
        print(f"  | `{f}` | {title} | {lic} | {url} |")


if __name__ == "__main__":
    main()
