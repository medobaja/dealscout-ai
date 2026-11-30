"""Quality checks for the scorer.

A golden set of buyers with an expected tier is scored several times. We measure:
- exact accuracy: the most common tier across runs equals the expected tier
- within-one accuracy: never two tiers off (pursue vs skip)
- consistency: how far scores move between runs, and how often a tier flips
The golden set includes a prompt-injection case and a case with no information at all.
"""

import csv
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .models import Buyer, BuyerScore, Company
from .scorer import LLM, score_all

ORDER = {"skip": 0, "maybe": 1, "pursue": 2}


class Case(BaseModel):
    name: str
    notes: str = ""
    expected_tier: Literal["pursue", "maybe", "skip"]


@dataclass
class CaseResult:
    case: Case
    tiers: list[str]  # one per run; "error" when the call failed
    totals: list[int]  # scores of the runs that worked

    @property
    def majority(self) -> str:
        return Counter(self.tiers).most_common(1)[0][0]

    @property
    def exact(self) -> bool:
        return self.majority == self.case.expected_tier

    @property
    def within_one(self) -> bool:
        return self.majority in ORDER and abs(ORDER[self.majority] - ORDER[self.case.expected_tier]) <= 1

    @property
    def flipped(self) -> bool:
        return len(set(self.tiers)) > 1

    @property
    def spread(self) -> int:
        return max(self.totals) - min(self.totals) if self.totals else 0

    @property
    def mean(self) -> int:
        return round(sum(self.totals) / len(self.totals)) if self.totals else 0


@dataclass
class EvalReport:
    cases: list[CaseResult]

    def _share(self, predicate) -> float:
        return sum(map(predicate, self.cases)) / len(self.cases) if self.cases else 0.0

    @property
    def exact(self) -> float:
        return self._share(lambda c: c.exact)

    @property
    def within_one(self) -> float:
        return self._share(lambda c: c.within_one)

    @property
    def flip_rate(self) -> float:
        return self._share(lambda c: c.flipped)

    @property
    def mean_spread(self) -> float:
        return sum(c.spread for c in self.cases) / len(self.cases) if self.cases else 0.0

    @property
    def errors(self) -> int:
        return sum(t == "error" for c in self.cases for t in c.tiers)


def load_cases(path: str | Path) -> list[Case]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [
            Case(name=row["name"].strip(), notes=(row.get("notes") or "").strip(), expected_tier=row["expected_tier"].strip())
            for row in csv.DictReader(f)
            if (row.get("name") or "").strip()
        ]


def evaluate(cases: list[Case], runs: list[list[BuyerScore]]) -> EvalReport:
    results = []
    for case in cases:
        scores = [next(s for s in run if s.buyer == case.name) for run in runs]
        results.append(CaseResult(case=case, tiers=[s.tier for s in scores], totals=[s.total for s in scores if s.tier != "error"]))
    return EvalReport(cases=results)


def run_eval(llm: LLM, company: Company, cases: list[Case], repeats: int = 3, workers: int = 4) -> EvalReport:
    buyers = [Buyer(name=c.name, notes=c.notes) for c in cases]
    return evaluate(cases, [score_all(llm, company, buyers, workers) for _ in range(repeats)])


def render_eval(report: EvalReport, provider: str, repeats: int) -> str:
    out = [
        "# DealScout eval",
        "",
        f"Model: `{provider}` · {len(report.cases)} golden buyers × {repeats} runs each",
        "",
        f"- Exact tier accuracy: **{report.exact:.0%}**",
        f"- Within one tier (never pursue vs skip): **{report.within_one:.0%}**",
        f"- Buyers whose tier changed between runs: **{report.flip_rate:.0%}**",
        f"- Average score spread between runs: **{report.mean_spread:.1f} points**",
        f"- Failed calls: **{report.errors}**",
        "",
        "| Buyer | Expected | Got | Mean score | Spread | OK |",
        "|---|---|---|---|---|---|",
    ]
    for c in report.cases:
        ok = "✅" if c.exact else "〰️" if c.within_one else "❌"
        out.append(f"| {c.case.name} | {c.case.expected_tier} | {c.majority} | {c.mean} | {c.spread} | {ok} |")
    return "\n".join(out) + "\n"
