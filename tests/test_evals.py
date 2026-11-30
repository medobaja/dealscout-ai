from dealscout.evals import Case, evaluate, load_cases, render_eval
from dealscout.models import BuyerScore


def score(buyer, total):
    tier = "pursue" if total >= 70 else "maybe" if total >= 40 else "skip"
    return BuyerScore(buyer=buyer, total=total, tier=tier, provider="fake")


def failed(buyer):
    return BuyerScore(buyer=buyer, total=0, tier="error", provider="fake", error="API down")


CASES = [
    Case(name="Strong", notes="", expected_tier="pursue"),
    Case(name="Middle", notes="", expected_tier="maybe"),
    Case(name="Weak", notes="", expected_tier="skip"),
]


def test_load_cases(tmp_path):
    path = tmp_path / "golden.csv"
    path.write_text('name,notes,expected_tier\nTrimline,"Buys fleet software",pursue\nOrbitPay,,skip\n', encoding="utf-8")
    cases = load_cases(path)
    assert [(c.name, c.expected_tier) for c in cases] == [("Trimline", "pursue"), ("OrbitPay", "skip")]


def test_accuracy_uses_the_majority_tier_over_repeats():
    repeats = [
        [score("Strong", 90), score("Middle", 72), score("Weak", 10)],  # Middle lands one tier too high
        [score("Strong", 85), score("Middle", 55), score("Weak", 12)],
        [score("Strong", 88), score("Middle", 50), score("Weak", 45)],  # Weak flips once
    ]
    report = evaluate(CASES, repeats)
    assert report.exact == 1.0  # majority tiers: pursue, maybe, skip
    assert report.within_one == 1.0
    weak = report.cases[2]
    assert weak.tiers == ["skip", "skip", "maybe"]
    assert weak.flipped
    assert weak.spread == 35
    assert report.flip_rate == 2 / 3  # Middle and Weak changed tier at least once


def test_two_tiers_off_is_not_within_one():
    report = evaluate([Case(name="Weak", notes="", expected_tier="skip")], [[score("Weak", 95)]])
    assert report.exact == 0.0
    assert report.within_one == 0.0


def test_failed_calls_count_as_wrong_and_are_reported():
    report = evaluate([Case(name="Strong", notes="", expected_tier="pursue")], [[failed("Strong")], [failed("Strong")]])
    assert report.errors == 2
    assert report.exact == 0.0
    assert report.cases[0].majority == "error"


def test_render_shows_a_row_per_case_and_the_summary():
    report = evaluate(CASES, [[score("Strong", 90), score("Middle", 50), score("Weak", 10)]])
    text = render_eval(report, provider="fake", repeats=1)
    assert "| Strong | pursue | pursue | 90 | 0 | ✅ |" in text
    assert "Exact tier accuracy: **100%**" in text
