"""Reading inputs (company JSON, buyers CSV) and writing the Markdown report."""

import csv
from pathlib import Path

from .models import Buyer, BuyerScore, Company
from .scorer import MAYBE_AT, PURSUE_AT


def load_company(path: str | Path) -> Company:
    return Company.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_buyers(path: str | Path) -> list[Buyer]:
    """CSV with a required `name` column and optional `website` and `notes` columns."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [
        Buyer(name=row["name"].strip(), website=(row.get("website") or "").strip(), notes=(row.get("notes") or "").strip())
        for row in rows
        if (row.get("name") or "").strip()
    ]


def render_report(company: Company, results: list[BuyerScore]) -> str:
    provider = results[0].provider if results else "-"
    out = [
        f"# DealScout report: {company.name}",
        "",
        f"{len(results)} buyers scored with `{provider}`. Pursue {PURSUE_AT}+ · Maybe {MAYBE_AT}-{PURSUE_AT - 1} · Skip below {MAYBE_AT}.",
        "",
        "| # | Buyer | Score | Tier | Confidence |",
        "|---|---|---|---|---|",
    ]
    for rank, r in enumerate(results, 1):
        confidence = r.assessment.confidence if r.assessment else "-"
        out.append(f"| {rank} | {r.buyer} | {r.total} | {r.tier} | {confidence} |")
    for rank, r in enumerate(results, 1):
        out += ["", f"## {rank}. {r.buyer}: {r.total}/100 ({r.tier})", ""]
        if r.assessment is None:
            out.append(f"Could not score this buyer: {r.error}")
            continue
        s = r.assessment.sub_scores
        out.append(
            f"Strategic fit {s.strategic_fit}/40 · Financial capacity {s.financial_capacity}/25 · "
            f"Acquisition appetite {s.acquisition_appetite}/20 · Timing {s.timing_signals}/15"
        )
        for title, items in [("Why", r.assessment.reasons), ("Risks", r.assessment.risks), ("Evidence", r.assessment.evidence)]:
            if items:
                out += ["", f"**{title}**"] + [f"- {item}" for item in items]
    return "\n".join(out) + "\n"
