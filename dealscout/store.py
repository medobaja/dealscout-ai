"""SQLite storage for runs and the human review step. The AI's answer is stored once and never overwritten;
the reviewer's decision lives next to it."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .models import BuyerScore, Company
from .scorer import tier_for

SCHEMA = """
create table if not exists runs (
    id integer primary key,
    created_at text not null,
    company text not null,          -- Company JSON
    provider text not null
);
create table if not exists results (
    run_id integer not null references runs(id),
    buyer text not null,
    rank integer not null,          -- AI rank at save time
    score text not null,            -- BuyerScore JSON: the AI's answer
    status text not null default 'pending' check (status in ('pending', 'approved', 'edited', 'rejected')),
    final_total integer check (final_total between 0 and 100),
    note text not null default '',
    reviewed_at text,
    primary key (run_id, buyer)
);
"""


class ReviewError(ValueError):
    """A review that breaks the rules (unknown buyer, missing score or note, ...)."""


class Reviewed(BaseModel):
    score: BuyerScore
    status: Literal["pending", "approved", "edited", "rejected"] = "pending"
    final_total: int | None = None
    note: str = ""
    reviewed_at: str | None = None

    @property
    def effective_total(self) -> int:
        return self.final_total if self.final_total is not None else self.score.total

    @property
    def effective_tier(self) -> str:
        if self.status == "rejected":
            return "rejected"
        if self.score.tier == "error" and self.final_total is None:
            return "error"
        return tier_for(self.effective_total)


def shortlist(rows: list[Reviewed]) -> list[str]:
    """Buyers a human signed off on (approved or edited) that still land in the pursue tier."""
    return [r.score.buyer for r in rows if r.status in ("approved", "edited") and r.effective_tier == "pursue"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path = "dealscout.db"):
        # check_same_thread=False: the web app serves each page from its own thread; writes are tiny and serialized by SQLite.
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)

    def save_run(self, company: Company, results: list[BuyerScore]) -> int:
        provider = results[0].provider if results else ""
        with self.db:
            run_id = self.db.execute(
                "insert into runs (created_at, company, provider) values (?, ?, ?)", (_now(), company.model_dump_json(), provider)
            ).lastrowid
            self.db.executemany(
                "insert into results (run_id, buyer, rank, score) values (?, ?, ?, ?)",
                [(run_id, r.buyer, rank, r.model_dump_json()) for rank, r in enumerate(results, 1)],
            )
        return run_id

    def runs(self) -> list[tuple[int, str, str, int, int]]:
        """(id, created_at, company name, buyers, pending reviews), newest first."""
        rows = self.db.execute(
            """select r.id, r.created_at, json_extract(r.company, '$.name'), count(x.buyer),
                      sum(x.status = 'pending')
               from runs r left join results x on x.run_id = r.id group by r.id order by r.id desc"""
        )
        return list(rows)

    def latest_run_id(self) -> int | None:
        row = self.db.execute("select max(id) from runs").fetchone()
        return row[0]

    def company(self, run_id: int) -> Company:
        row = self.db.execute("select company from runs where id = ?", (run_id,)).fetchone()
        if row is None:
            raise ReviewError(f"No run {run_id}")
        return Company.model_validate_json(row[0])

    def results(self, run_id: int) -> list[Reviewed]:
        rows = self.db.execute(
            "select score, status, final_total, note, reviewed_at from results where run_id = ? order by rank", (run_id,)
        )
        reviewed = [
            Reviewed(score=BuyerScore.model_validate_json(s), status=st, final_total=ft, note=n, reviewed_at=at)
            for s, st, ft, n, at in rows
        ]
        # Rejected buyers sink to the bottom; everyone else is ordered by the human-approved (or AI) score.
        return sorted(reviewed, key=lambda r: (r.status != "rejected", r.effective_total), reverse=True)

    def review(self, run_id: int, buyer: str, action: str, score: int | None = None, note: str = "") -> Reviewed:
        row = self.db.execute("select score from results where run_id = ? and buyer = ?", (run_id, buyer)).fetchone()
        if row is None:
            raise ReviewError(f"No buyer {buyer!r} in run {run_id}")
        ai = BuyerScore.model_validate_json(row[0])
        note = note.strip()
        if action == "approve":
            if ai.tier == "error":
                raise ReviewError(f"{buyer} was not scored (the AI call failed); reject it or rerun.")
            status, final = "approved", ai.total
        elif action == "edit":
            if score is None or not 0 <= score <= 100:
                raise ReviewError("An edit needs a score from 0 to 100.")
            if not note:
                raise ReviewError("An edit needs a note that explains the change.")
            status, final = "edited", score
        elif action == "reject":
            status, final = "rejected", None
        else:
            raise ReviewError(f"Unknown action {action!r}: use approve, edit or reject")
        with self.db:
            self.db.execute(
                "update results set status = ?, final_total = ?, note = ?, reviewed_at = ? where run_id = ? and buyer = ?",
                (status, final, note, _now(), run_id, buyer),
            )
        return next(r for r in self.results(run_id) if r.score.buyer == buyer)
