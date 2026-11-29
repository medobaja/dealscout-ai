import json

import httpx

from dealscout.models import Assessment, BuyerScore, SubScores
from dealscout.notify import notify, summary
from dealscout.store import Reviewed


def row(buyer, total, status="pending", final=None):
    a = Assessment(
        sub_scores=SubScores(strategic_fit=min(total, 40), financial_capacity=0, acquisition_appetite=0, timing_signals=0),
        reasons=[], risks=[], evidence=[], confidence="low",
    )
    score = BuyerScore(buyer=buyer, total=total, tier="pursue" if total >= 70 else "skip", provider="fake", assessment=a)
    return Reviewed(score=score, status=status, final_total=final)


def test_summary_lists_top_matches_shortlist_and_pending():
    rows = [row("Trimline", 90, "approved", 90), row("Gulf", 60), row("Atlas", 10), row("Orbit", 5)]
    text = summary("RouteWise", 7, rows)
    assert "DealScout run 7: RouteWise" in text
    assert "4 buyers scored · 3 waiting for review" in text
    assert "Top matches: Trimline (90), Gulf (60), Atlas (10)" in text
    assert "Approved shortlist: Trimline" in text


def test_notify_posts_slack_style_json():
    sent = []

    def handler(request):
        sent.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, text="ok")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert notify("hello", url="https://hooks.example/abc", http=http) is True
    assert sent == [("https://hooks.example/abc", {"text": "hello"})]


def test_notify_without_a_url_does_nothing(monkeypatch):
    monkeypatch.delenv("DEALSCOUT_WEBHOOK_URL", raising=False)
    assert notify("hello") is False


def test_a_failing_webhook_never_breaks_the_run():
    http = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    assert notify("hello", url="https://hooks.example/abc", http=http) is False
