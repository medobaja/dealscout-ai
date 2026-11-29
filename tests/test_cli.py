import json

from dealscout import cli
from dealscout.models import Assessment, SubScores


class FakeLLM:
    name = "fake"

    def assess(self, system, prompt):
        fit = 38 if "Buyer: Trimline\n" in prompt else 5
        return Assessment(
            sub_scores=SubScores(strategic_fit=fit, financial_capacity=20, acquisition_appetite=15, timing_signals=10),
            reasons=["fits"], risks=[], evidence=["notes"], confidence="high",
        )


def test_run_review_report_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "make_llm", lambda provider=None: FakeLLM())
    company = tmp_path / "company.json"
    company.write_text(json.dumps({"name": "RouteWise", "industry": "SaaS", "description": "Fleet software"}), encoding="utf-8")
    buyers = tmp_path / "buyers.csv"
    buyers.write_text("name,notes\nTrimline,Buys fleet software\nOrbitPay,Small fintech\n", encoding="utf-8")
    db = str(tmp_path / "t.db")

    assert cli.main(["run", str(company), str(buyers), "--db", db]) == 0
    assert cli.main(["review", "1", "Trimline", "approve", "--db", db]) == 0
    assert cli.main(["review", "1", "OrbitPay", "edit", "--score", "50", "--db", db]) == 2  # missing note
    assert cli.main(["report", "--db", db, "--out", str(tmp_path / "out")]) == 0

    report = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "**Approved shortlist:** Trimline" in report
    assert "1 of 2 buyers still need human review" in report
