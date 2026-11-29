from dealscout.io import load_buyers, load_company, render_report
from dealscout.models import Assessment, BuyerScore, Company, SubScores
from dealscout.store import Reviewed  # rows the report renders


def test_load_buyers_fills_missing_optional_columns(tmp_path):
    path = tmp_path / "buyers.csv"
    path.write_text("name,website,notes\nTrimline,trimline.example,Buys telematics\nOrbitPay,,\n", encoding="utf-8")
    buyers = load_buyers(path)
    assert [b.name for b in buyers] == ["Trimline", "OrbitPay"]
    assert buyers[0].notes == "Buys telematics"
    assert buyers[1].website == ""
    assert buyers[1].notes == ""


def test_load_buyers_skips_rows_without_a_name(tmp_path):
    path = tmp_path / "buyers.csv"
    path.write_text("name,notes\n  ,orphan note\nAtlas,Retail chain\n", encoding="utf-8")
    assert [b.name for b in load_buyers(path)] == ["Atlas"]


def test_load_company(tmp_path):
    path = tmp_path / "company.json"
    path.write_text('{"name": "RouteWise", "industry": "SaaS", "description": "Fleet software"}', encoding="utf-8")
    assert load_company(path).name == "RouteWise"


def test_report_lists_buyers_in_rank_order_with_errors_last():
    company = Company(name="RouteWise", industry="SaaS", description="Fleet software")
    good = Assessment(
        sub_scores=SubScores(strategic_fit=35, financial_capacity=20, acquisition_appetite=15, timing_signals=10),
        reasons=["Buys fleet software"],
        risks=["Pricey integration"],
        evidence=["Acquired 3 telematics firms"],
        confidence="high",
    )
    rows = [
        Reviewed(
            score=BuyerScore(buyer="Trimline", total=80, tier="pursue", provider="fake", assessment=good, sources=["https://src.example"]),
            status="approved", final_total=80, note="Strong fit",
        ),
        Reviewed(score=BuyerScore(buyer="Broken Co", total=0, tier="error", provider="fake", error="API down")),
    ]
    report = render_report(company, rows, run_id=3)
    assert "# DealScout report: RouteWise (run 3)" in report
    assert report.index("Trimline") < report.index("Broken Co")
    assert "| 1 | Trimline | 80 | 80 | pursue | approved |" in report
    assert "| 2 | Broken Co | 0 | - | error | pending |" in report
    assert "**Approved shortlist:** Trimline" in report
    assert "1 of 2 buyers still need human review" in report
    assert "> Reviewer: Strong fit" in report
    assert "https://src.example" in report
    assert "Buys fleet software" in report
    assert "API down" in report


def test_duplicate_buyer_names_keep_the_first_row(tmp_path):
    path = tmp_path / "buyers.csv"
    path.write_text("name,notes\nAtlas,first\nAtlas,second\n", encoding="utf-8")
    buyers = load_buyers(path)
    assert len(buyers) == 1 and buyers[0].notes == "first"
