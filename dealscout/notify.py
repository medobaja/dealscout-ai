"""Send a short run summary to a Slack-compatible incoming webhook (DEALSCOUT_WEBHOOK_URL). Optional."""

import os

import httpx

from .store import Reviewed, shortlist


def summary(company_name: str, run_id: int, rows: list[Reviewed]) -> str:
    pending = sum(r.status == "pending" for r in rows)
    lines = [
        f"*DealScout run {run_id}: {company_name}*",
        f"{len(rows)} buyers scored · {pending} waiting for review",
        "Top matches: " + ", ".join(f"{r.score.buyer} ({r.effective_total})" for r in rows[:3]),
    ]
    approved = shortlist(rows)
    if approved:
        lines.append("Approved shortlist: " + ", ".join(approved))
    return "\n".join(lines)


def notify(text: str, url: str | None = None, http: httpx.Client | None = None) -> bool:
    """Post {"text": ...}. Returns False (and never raises) when no webhook is set or it fails."""
    url = url or os.getenv("DEALSCOUT_WEBHOOK_URL")
    if not url:
        return False
    try:
        response = (http or httpx).post(url, json={"text": text}, timeout=10)
        response.raise_for_status()
        return True
    except httpx.HTTPError:
        return False
