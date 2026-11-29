"""Reading inputs (company JSON, buyers CSV) and writing the Markdown report."""

import csv
from pathlib import Path

from .models import Buyer, Company
from .scorer import MAYBE_AT, PURSUE_AT
from .store import Reviewed


def load_company(path: str | Path) -> Company:
    return Company.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_buyers(path: str | Path) -> list[Buyer]:
    """CSV with a required `name` column and optional `website` and `notes` columns. Duplicate names keep the first row."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    buyers: dict[str, Buyer] = {}
    for row in rows:
        name = (row.get("name") or "").strip()
        if name and name not in buyers:
            buyers[name] = Buyer(name=name, website=(row.get("website") or "").strip(), notes=(row.get("notes") or "").strip())
    return list(buyers.values())


def render_report(company: Company, rows: list[Reviewed], run_id: int | None = None) -> str:
    provider = rows[0].score.provider if rows else "-"
    shortlist = [r.score.buyer for r in rows if r.status in ("approved", "edited") and r.effective_tier == "pursue"]
    pending = sum(r.status == "pending" for r in rows)
    title = f"# DealScout report: {company.name}" + (f" (run {run_id})" if run_id else "")
    out = [
        title,
        "",
        f"{len(rows)} buyers scored with `{provider}`. Pursue {PURSUE_AT}+ · Maybe {MAYBE_AT}-{PURSUE_AT - 1} · Skip below {MAYBE_AT}.",
        "",
        f"**Approved shortlist:** {', '.join(shortlist) if shortlist else 'none yet'}",
        "",
        f"{pending} of {len(rows)} buyers still need human review.",
        "",
        "| # | Buyer | AI score | Final | Tier | Review |",
        "|---|---|---|---|---|---|",
    ]
    for rank, r in enumerate(rows, 1):
        final = r.final_total if r.final_total is not None else "-"
        out.append(f"| {rank} | {r.score.buyer} | {r.score.total} | {final} | {r.effective_tier} | {r.status} |")
    for rank, r in enumerate(rows, 1):
        s = r.score
        out += ["", f"## {rank}. {s.buyer}: {r.effective_total}/100 ({r.effective_tier}) · {r.status}", ""]
        if r.note:
            out += [f"> Reviewer: {r.note}", ""]
        if s.assessment is None:
            out.append(f"Could not score this buyer: {s.error}")
        else:
            sub = s.assessment.sub_scores
            out.append(
                f"AI sub-scores: strategic fit {sub.strategic_fit}/40 · financial capacity {sub.financial_capacity}/25 · "
                f"acquisition appetite {sub.acquisition_appetite}/20 · timing {sub.timing_signals}/15 · "
                f"confidence {s.assessment.confidence}"
            )
            for heading, items in [("Why", s.assessment.reasons), ("Risks", s.assessment.risks), ("Evidence", s.assessment.evidence)]:
                if items:
                    out += ["", f"**{heading}**"] + [f"- {item}" for item in items]
        if s.sources:
            out += ["", "**Sources**"] + [f"- {url}" for url in s.sources[:8]]
    return "\n".join(out) + "\n"
