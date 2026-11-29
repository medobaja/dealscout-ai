"""Free, keyless web research for a buyer: Wikipedia for the overview, Google News for recent events.

Each source is optional: if one fails, the notes say so and the other still counts.
"""

import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx

from .models import Buyer

HEADERS = {"User-Agent": "DealScoutAI/0.1 (portfolio project; https://github.com/medobaja)"}
WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
NEWS_RSS = "https://news.google.com/rss/search"
NEWS_TERMS = "acquisition OR acquires OR acquired OR expansion OR funding OR revenue OR partnership"


class Researcher:
    def __init__(self, http: httpx.Client | None = None, max_news: int = 8):
        self.http = http or httpx.Client(timeout=20, headers=HEADERS, follow_redirects=True)
        self.max_news = max_news

    def research(self, buyer: Buyer) -> Buyer:
        """Return a copy of the buyer with research appended to its notes and sources."""
        lines, sources = [], []
        for label, fetch in [("Wikipedia", self._wikipedia), ("News", self._news)]:
            try:
                found_lines, found_sources = fetch(buyer.name)
            except (httpx.HTTPError, ValueError, KeyError, ET.ParseError) as exc:
                lines.append(f"({label} lookup failed: {type(exc).__name__})")
                continue
            lines += found_lines
            sources += found_sources
        research = ["Automated web research (may include unrelated results):", *(lines or ["No public information found."])]
        notes = "\n".join(filter(None, [buyer.notes, *research]))
        return buyer.model_copy(update={"notes": notes, "sources": buyer.sources + sources})

    def _wikipedia(self, name: str) -> tuple[list[str], list[str]]:
        search = self.http.get(WIKI_API, params={"action": "query", "list": "search", "srsearch": f"{name} company", "srlimit": 1, "format": "json"})
        search.raise_for_status()
        hits = search.json()["query"]["search"]
        if not hits:
            return [], []
        title = hits[0]["title"]
        summary = self.http.get(WIKI_SUMMARY.format(title=quote(title.replace(" ", "_"), safe="")))
        summary.raise_for_status()
        page = summary.json()
        url = page.get("content_urls", {}).get("desktop", {}).get("page") or f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
        return [f"Wikipedia, {title} ({page.get('description') or 'no description'}): {page.get('extract', '')}"], [url]

    def _news(self, name: str) -> tuple[list[str], list[str]]:
        response = self.http.get(NEWS_RSS, params={"q": f'"{name}" ({NEWS_TERMS})', "hl": "en-US", "gl": "US", "ceid": "US:en"})
        response.raise_for_status()
        lines, sources = [], []
        for item in ET.fromstring(response.content).findall("./channel/item")[: self.max_news]:
            try:
                date = parsedate_to_datetime(item.findtext("pubDate", "")).date().isoformat()
            except (TypeError, ValueError):
                date = "undated"
            lines.append(f"News {date}: {item.findtext('title', '').strip()}")
            sources.append(item.findtext("link", "").strip())
        return lines, sources
