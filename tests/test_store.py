import pytest

from dealscout.models import Assessment, BuyerScore, Company, SubScores
from dealscout.store import ReviewError, Store

COMPANY = Company(name="RouteWise", industry="SaaS", description="Fleet software")


def scored(buyer, fit, money=20, appetite=15, timing=10):
    a = Assessment(
        sub_scores=SubScores(strategic_fit=fit, financial_capacity=money, acquisition_appetite=appetite, timing_signals=timing),
        reasons=["r"], risks=[], evidence=["e"], confidence="medium",
    )
    total = a.sub_scores.total
    tier = "pursue" if total >= 70 else "maybe" if total >= 40 else "skip"
    return BuyerScore(buyer=buyer, total=total, tier=tier, provider="fake", assessment=a, sources=[f"https://{buyer}.example"])


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "test.db")
    s.run_id = s.save_run(COMPANY, [
        scored("Trimline", 35),  # 80
        scored("Gulf", 15),  # 60
        BuyerScore(buyer="Broken", total=0, tier="error", provider="fake", error="API down"),
    ])
    return s


def test_saved_runs_load_back_pending_and_in_order(store):
    rows = store.results(store.run_id)
    assert [r.score.buyer for r in rows] == ["Trimline", "Gulf", "Broken"]
    assert all(r.status == "pending" for r in rows)
    assert [s.url for s in rows[0].score.sources] == ["https://Trimline.example"]  # a bare URL still loads
    assert store.company(store.run_id).name == "RouteWise"
    assert store.latest_run_id() == store.run_id


def test_approve_keeps_the_ai_score(store):
    row = store.review(store.run_id, "Trimline", "approve")
    assert row.status == "approved"
    assert row.final_total == 80
    assert row.effective_tier == "pursue"
    assert row.reviewed_at


def test_edit_needs_a_score_and_a_note(store):
    with pytest.raises(ReviewError, match="score"):
        store.review(store.run_id, "Gulf", "edit", note="They just raised money")
    with pytest.raises(ReviewError, match="note"):
        store.review(store.run_id, "Gulf", "edit", score=75)
    with pytest.raises(ReviewError, match="score"):
        store.review(store.run_id, "Gulf", "edit", score=120, note="too high")


def test_edit_changes_the_final_score_and_tier_and_reorders(store):
    row = store.review(store.run_id, "Gulf", "edit", score=90, note="New CEO wants to buy")
    assert (row.status, row.final_total, row.effective_tier, row.note) == ("edited", 90, "pursue", "New CEO wants to buy")
    assert row.score.total == 60  # the AI's answer is never overwritten
    assert store.results(store.run_id)[0].score.buyer == "Gulf"


def test_rejected_buyers_drop_to_the_bottom(store):
    store.review(store.run_id, "Trimline", "reject", note="Competitor, not a buyer")
    rows = store.results(store.run_id)
    assert rows[-1].score.buyer == "Trimline"
    assert rows[-1].effective_tier == "rejected"


def test_unscored_buyers_cannot_be_approved(store):
    with pytest.raises(ReviewError, match="not scored"):
        store.review(store.run_id, "Broken", "approve")
    assert store.review(store.run_id, "Broken", "reject").status == "rejected"


def test_review_checks_the_buyer_and_the_action(store):
    with pytest.raises(ReviewError, match="No buyer"):
        store.review(store.run_id, "Nobody", "approve")
    with pytest.raises(ReviewError, match="Unknown action"):
        store.review(store.run_id, "Gulf", "maybe")
