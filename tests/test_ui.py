from dealscout.models import Assessment, BuyerScore, Source, SubScores
from dealscout.store import Reviewed
from dealscout.ui import buyer_details, buyer_header, leaderboard, number, overview, safe_url, score_bar


def reviewed(buyer="Trimline", sources=(), status="pending", note=""):
    a = Assessment(
        sub_scores=SubScores(strategic_fit=35, financial_capacity=25, acquisition_appetite=0, timing_signals=15),
        reasons=["Buys <b>fleet</b> software"], risks=[], evidence=["Acquired 3 firms"], confidence="high",
    )
    score = BuyerScore(buyer=buyer, total=75, tier="pursue", provider="fake", assessment=a, sources=list(sources))
    return Reviewed(score=score, status=status, note=note)


def test_bar_segments_are_filled_by_points_earned():
    html = score_bar(reviewed())
    assert 'style="flex:40"' in html and "width:88%" in html  # 35 of 40
    assert "width:100%" in html  # 25 of 25
    assert "width:0%" in html  # 0 of 20
    assert 'aria-label="Strategic fit 35 of 40, Money 25 of 25, Appetite 0 of 20, Timing 15 of 15"' in html


def test_numbers_are_readable_without_the_animation():
    assert 'aria-label="75"' in number(75)


def test_names_and_llm_text_are_escaped():
    r = reviewed(buyer='<img src=x onerror="alert(1)">', note="<script>bad()</script>")
    assert "<img src=x" not in leaderboard([r])
    assert "&lt;img" in buyer_header(r)
    details = buyer_details(r)
    assert "<script>" not in details and "&lt;script&gt;" in details
    assert "Buys &lt;b&gt;fleet&lt;/b&gt; software" in details


def test_only_web_links_are_clickable():
    assert safe_url("https://news.example/a") == "https://news.example/a"
    assert safe_url("javascript:alert(1)") is None
    r = reviewed(sources=[Source(title="Real", url="https://news.example/a"), Source(title="Sneaky", url="javascript:alert(1)")])
    details = buyer_details(r)
    assert '<a href="https://news.example/a"' in details
    assert "javascript:" not in details
    assert "<li>Sneaky</li>" in details


def test_overview_counts_decisions():
    rows = [reviewed("A", status="approved"), reviewed("B")]
    html = overview(rows)
    assert "1 of 2 decisions made" in html
    assert 'aria-valuenow="1"' in html
