import httpx

from dealscout.models import Buyer
from dealscout.research import Researcher, research_all

SEARCH = {"query": {"search": [{"title": "Aramex"}]}}
SUMMARY = {
    "description": "Emirati logistics company",
    "extract": "Aramex is an Emirati multinational logistics, courier and package delivery company.",
    "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Aramex"}},
}
RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Aramex buys Irish courier - Gulf Business</title><link>https://news.example/1</link>
<pubDate>Tue, 15 Jul 2026 08:00:00 GMT</pubDate></item>
<item><title>Aramex opens Saudi hub - Arab News</title><link>https://news.example/2</link>
<pubDate>not a date</pubDate></item>
</channel></rss>"""


def researcher(wiki_status=200, news_status=200):
    seen = []

    def handler(request):
        seen.append(request)
        url = str(request.url)
        if "w/api.php" in url:
            return httpx.Response(wiki_status, json=SEARCH)
        if "page/summary" in url:
            return httpx.Response(wiki_status, json=SUMMARY)
        if "news.google.com" in url:
            return httpx.Response(news_status, text=RSS)
        raise AssertionError(f"unexpected URL {url}")

    return Researcher(http=httpx.Client(transport=httpx.MockTransport(handler))), seen


def test_research_adds_wikipedia_and_news_with_sources():
    r, _ = researcher()
    buyer = r.research(Buyer(name="Aramex"))
    assert "Emirati multinational logistics" in buyer.notes
    assert "Emirati logistics company" in buyer.notes
    assert "News 2026-07-15: Aramex buys Irish courier - Gulf Business" in buyer.notes
    assert "News undated: Aramex opens Saudi hub - Arab News" in buyer.notes
    assert [s.url for s in buyer.sources] == ["https://en.wikipedia.org/wiki/Aramex", "https://news.example/1", "https://news.example/2"]
    assert [s.title for s in buyer.sources] == [
        "Wikipedia: Aramex",
        "2026-07-15 · Aramex buys Irish courier - Gulf Business",
        "undated · Aramex opens Saudi hub - Arab News",
    ]


def test_research_all_keeps_the_buyer_order():
    r, _ = researcher()
    buyers = research_all(r, [Buyer(name="Aramex"), Buyer(name="Aramex Two")], workers=2)
    assert [b.name for b in buyers] == ["Aramex", "Aramex Two"]


def test_news_query_quotes_the_buyer_name():
    r, seen = researcher()
    r.research(Buyer(name="Aramex"))
    news = next(req for req in seen if "news.google.com" in str(req.url))
    assert '"Aramex"' in news.url.params["q"]


def test_one_failing_source_does_not_stop_the_other():
    r, _ = researcher(wiki_status=500)
    buyer = r.research(Buyer(name="Aramex"))
    assert "Wikipedia lookup failed" in buyer.notes
    assert "Aramex buys Irish courier" in buyer.notes


def test_existing_notes_come_first():
    r, _ = researcher()
    buyer = r.research(Buyer(name="Aramex", notes="Met their CFO in March."))
    assert buyer.notes.startswith("Met their CFO in March.")
