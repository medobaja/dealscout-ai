from pathlib import Path

from streamlit.testing.v1 import AppTest

from dealscout.models import Assessment, BuyerScore, Company, SubScores
from dealscout.store import Store

APP = str(Path(__file__).parent.parent / "app.py")


def saved_run(db):
    a = Assessment(
        sub_scores=SubScores(strategic_fit=35, financial_capacity=20, acquisition_appetite=15, timing_signals=10),
        reasons=["Buys fleet software"], risks=[], evidence=["Acquired 3 firms"], confidence="high",
    )
    store = Store(db)
    run_id = store.save_run(
        Company(name="RouteWise", industry="SaaS", description="Fleet software"),
        [BuyerScore(buyer="Trimline", total=80, tier="pursue", provider="fake", assessment=a)],
    )
    return store, run_id


def test_app_shows_the_run_and_records_an_approval(tmp_path, monkeypatch):
    store, run_id = saved_run(tmp_path / "app.db")
    monkeypatch.setenv("DEALSCOUT_DB", str(tmp_path / "app.db"))

    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.title[0].value == "RouteWise"

    at.button(key=f"queue-approve-{run_id}-Trimline").click().run()
    assert not at.exception
    assert store.results(run_id)[0].status == "approved"
    assert at.toast[0].value == "Trimline approved"


def test_app_rejects_a_new_score_without_a_reason(tmp_path, monkeypatch):
    store, run_id = saved_run(tmp_path / "app.db")
    monkeypatch.setenv("DEALSCOUT_DB", str(tmp_path / "app.db"))

    at = AppTest.from_file(APP, default_timeout=30).run()
    at.slider(key=f"queue-slider-{run_id}-Trimline").set_value(50)
    at.button(key=f"queue-save-{run_id}-Trimline").click().run()
    assert "needs a note" in at.error[0].value
    assert store.results(run_id)[0].status == "pending"


def test_app_with_no_runs_explains_how_to_start(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALSCOUT_DB", str(tmp_path / "empty.db"))
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.title[0].value == "DealScout"
