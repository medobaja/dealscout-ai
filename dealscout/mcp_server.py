"""DealScout as an MCP server, so Claude (Desktop, Code, or any MCP client) can run and review buyer research.

Read tools never change anything. The two write tools go through the same rules as the review screen:
the AI score is never overwritten, an edit needs a reason, and decisions are recorded only when the user gives them.

Run it with:  uv run dealscout-mcp   (stdio transport)
"""

import os
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from .io import render_report
from .llm import LLMError, make_llm
from .models import Buyer, Company
from .pipeline import run_pipeline
from .research import Researcher
from .store import ReviewError, Reviewed, Store, shortlist
from .ui import SEGMENTS

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")  # MCP clients start servers from their own folder, so load the key explicitly

mcp = MCPServer(
    "dealscout_mcp",
    instructions=(
        "DealScout researches potential buyers for a company that is for sale and scores each one out of 100. "
        "Start with dealscout_list_runs or dealscout_get_run. Use dealscout_get_buyer for reasons, evidence and sources. "
        "Only record a decision with dealscout_review_buyer when the user has told you what to decide."
    ),
)

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
READ_WEB = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
CREATE_RUN = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)
RECORD = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)

RunId = Annotated[int, Field(ge=1, description="Run number, as shown by dealscout_list_runs (e.g. 2).")]
BuyerName = Annotated[str, Field(min_length=1, max_length=200, description="Buyer name exactly as listed in the run (e.g. 'Powerfleet').")]


class CompanyInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=200, description="Company that is for sale, e.g. 'RouteWise'.")
    industry: str = Field(min_length=1, max_length=200, description="e.g. 'Fleet management SaaS'.")
    description: str = Field(min_length=1, max_length=2000, description="What the company does, in a sentence or two.")
    region: str = Field(default="", max_length=200, description="Where it operates, e.g. 'North Africa and the Gulf'.")
    deal_notes: str = Field(default="", max_length=2000, description="What the sellers want, price, timing.")


class BuyerInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=200, description="Potential acquirer, e.g. 'Descartes Systems Group'.")
    website: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=4000, description="Anything already known: call notes, past deals.")


def _store() -> Store:
    return Store(os.getenv("DEALSCOUT_DB") or ROOT / "dealscout.db")


def _rows(store: Store, run_id: int) -> list[Reviewed]:
    rows = store.results(run_id)
    if not rows:
        raise ToolError(f"Run {run_id} does not exist. Call dealscout_list_runs to see the run numbers.")
    return rows


DECISION = {"pending": "waiting for review", "approved": "approved", "edited": "score changed", "rejected": "rejected"}


def _ranking(rows: list[Reviewed]) -> str:
    decision = DECISION
    lines = ["| # | Buyer | Score | Tier | Decision |", "|---|---|---|---|---|"]
    for rank, r in enumerate(rows, 1):
        lines.append(f"| {rank} | {r.score.buyer} | {r.effective_total} | {r.effective_tier} | {decision[r.status]} |")
    return "\n".join(lines)


@mcp.tool(annotations=READ)
def dealscout_list_runs() -> str:
    """List saved DealScout runs, newest first, with how many buyers still wait for a human decision."""
    runs = _store().runs()
    if not runs:
        return "No runs yet. Create one with dealscout_score_buyers."
    return "\n".join(f"- Run {rid}: {name}, {created[:10]}, {buyers} buyers, {pending} waiting for review" for rid, created, name, buyers, pending in runs)


@mcp.tool(annotations=READ)
def dealscout_get_run(run_id: Annotated[int | None, Field(ge=1, description="Run number; leave empty for the latest run.")] = None) -> str:
    """Show one run: the ranked buyers with score, tier and decision, the approved shortlist, and who still waits for review."""
    store = _store()
    run_id = run_id or store.latest_run_id()
    if run_id is None:
        raise ToolError("No runs yet. Create one with dealscout_score_buyers.")
    rows = _rows(store, run_id)
    company = store.company(run_id)
    waiting = [r.score.buyer for r in rows if r.status == "pending"]
    return "\n".join([
        f"# Run {run_id}: {company.name} ({company.industry})",
        "",
        _ranking(rows),
        "",
        f"Approved shortlist: {', '.join(shortlist(rows)) or 'none yet'}",
        f"Waiting for review: {', '.join(waiting) or 'nobody'}",
    ])


@mcp.tool(annotations=READ)
def dealscout_get_buyer(run_id: RunId, buyer: BuyerName) -> str:
    """Show everything about one buyer in a run: the four sub-scores, reasons, risks, evidence with its sources, and the decision so far."""
    rows = _rows(_store(), run_id)
    match = next((r for r in rows if r.score.buyer.lower() == buyer.strip().lower()), None)
    if match is None:
        raise ToolError(f"No buyer named {buyer!r} in run {run_id}. Buyers in this run: {', '.join(r.score.buyer for r in rows)}.")
    s = match.score
    out = [f"# {s.buyer}: {match.effective_total}/100, {match.effective_tier}, {DECISION[match.status]}"]
    if match.note:
        out.append(f"Reviewer note: {match.note}")
    if s.assessment is None:
        out.append(f"Could not be scored: {s.error}")
    else:
        sub = s.assessment.sub_scores
        scores = ", ".join(f"{label} {getattr(sub, field)}/{maximum}" for field, label, maximum in SEGMENTS)
        out.append(f"{scores}. AI confidence: {s.assessment.confidence}.")
        for heading, items in [("Why it fits", s.assessment.reasons), ("Risks", s.assessment.risks), ("Evidence", s.assessment.evidence)]:
            if items:
                out += ["", f"## {heading}", *[f"- {item}" for item in items]]
    if s.sources:
        out += ["", "## Sources", *[f"- [{src.title}]({src.url})" for src in s.sources[:8]]]
    return "\n".join(out)


@mcp.tool(annotations=READ_WEB)
def dealscout_research_buyer(
    name: BuyerName,
    notes: Annotated[str, Field(max_length=4000, description="Optional notes to keep at the top of the research.")] = "",
) -> str:
    """Look a company up on Wikipedia and Google News and return the facts found, with sources. Saves nothing."""
    found = Researcher().research(Buyer(name=name, notes=notes))
    sources = "\n".join(f"- [{s.title}]({s.url})" for s in found.sources[:10])
    return f"# Research: {name}\n\n{found.notes}\n\n## Sources\n{sources or '- none found'}"


@mcp.tool(annotations=CREATE_RUN)
def dealscout_score_buyers(
    company: CompanyInput,
    buyers: Annotated[list[BuyerInput], Field(min_length=1, max_length=25, description="Potential buyers to score (1-25).")],
    research: Annotated[bool, Field(description="Search Wikipedia and Google News for each buyer before scoring.")] = True,
) -> str:
    """Research and score potential buyers for a company, save them as a new run, and return the ranking.

    Uses the configured LLM (Gemini by default) once per buyer; every buyer starts as waiting for human review.
    """
    try:
        llm = make_llm()
    except LLMError as exc:
        raise ToolError(f"{exc}") from exc
    store = _store()
    run_id, results = run_pipeline(
        Company(**company.model_dump()), [Buyer(**b.model_dump()) for b in buyers], llm, store, research=research
    )
    failed = [r.buyer for r in results if r.tier == "error"]
    note = f"\nCould not score: {', '.join(failed)}. Their errors are shown by dealscout_get_buyer." if failed else ""
    return f"# Run {run_id} saved: {company.name}\n\n{_ranking(store.results(run_id))}{note}\n\nAll buyers are waiting for review."


@mcp.tool(annotations=RECORD)
def dealscout_review_buyer(
    run_id: RunId,
    buyer: BuyerName,
    action: Annotated[Literal["approve", "reject", "edit"], Field(description="approve keeps the AI score; edit sets a new score; reject removes the buyer.")],
    score: Annotated[int | None, Field(ge=0, le=100, description="New score, required for edit.")] = None,
    note: Annotated[str, Field(max_length=1000, description="Why. Required for edit.")] = "",
) -> str:
    """Record the user's decision on one buyer. Call this only when the user has explicitly told you the decision; never decide on your own.

    The AI score is kept unchanged next to the decision, and an edit needs a score and a note.
    """
    try:
        row = _store().review(run_id, buyer, action, score=score, note=note)
    except ReviewError as exc:
        raise ToolError(f"{exc}") from exc
    return f"{row.score.buyer}: {row.status}, final score {row.effective_total} ({row.effective_tier})."


@mcp.resource("dealscout://runs/{run_id}/report", mime_type="text/markdown", description="The full Markdown report for one run.")
def run_report(run_id: str) -> str:
    store = _store()
    return render_report(store.company(int(run_id)), store.results(int(run_id)), int(run_id))


@mcp.prompt(name="dealscout_review_session", description="Walk the user through the buyers that still need a decision.")
def review_session(run_id: str = "") -> str:
    target = f"run {run_id}" if run_id else "the latest run"
    return (
        f"Help me review the buyers in {target} of DealScout. Call dealscout_get_run first. "
        "Then take the buyers that are waiting for review one buyer at a time: show the score, the main reasons and risks, "
        "and the sources, then ask me to approve, reject or set a new score with a reason. "
        "Record my answer with dealscout_review_buyer only after I give it, and finish with the approved shortlist."
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
