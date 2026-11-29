"""Data shapes shared by every part of DealScout. Pydantic validates them, so bad LLM output fails loudly."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Source(BaseModel):
    """Where a research fact came from."""

    title: str
    url: str

    @model_validator(mode="before")
    @classmethod
    def _from_bare_url(cls, value):  # runs saved before titles existed stored plain URLs
        return {"title": value, "url": value} if isinstance(value, str) else value


class Company(BaseModel):
    """The company that is for sale."""

    name: str
    industry: str
    description: str
    region: str = ""
    revenue_usd_m: float | None = None
    deal_notes: str = ""


class Buyer(BaseModel):
    """A potential acquirer, with whatever research or call notes we have on it."""

    name: str
    website: str = ""
    notes: str = ""
    sources: list["Source"] = []


class SubScores(BaseModel):
    """Four weighted criteria. Their maximums add up to 100."""

    strategic_fit: int = Field(ge=0, le=40, description="Product, customer and market overlap with the company (0-40).")
    financial_capacity: int = Field(ge=0, le=25, description="Can the buyer afford a deal of this size? (0-25).")
    acquisition_appetite: int = Field(ge=0, le=20, description="Track record and stated interest in acquisitions (0-20).")
    timing_signals: int = Field(ge=0, le=15, description="Recent events that make a deal likely now (0-15).")

    @property
    def total(self) -> int:
        return self.strategic_fit + self.financial_capacity + self.acquisition_appetite + self.timing_signals


class Assessment(BaseModel):
    """What the LLM returns for one buyer."""

    sub_scores: SubScores
    reasons: list[str] = Field(description="Why this buyer fits, most important first. 1-4 short sentences.")
    risks: list[str] = Field(description="What could stop the deal or what is unknown. 0-4 short sentences.")
    evidence: list[str] = Field(description="Facts taken from the buyer notes that support the scores. Never invent facts.")
    confidence: Literal["low", "medium", "high"] = Field(description="How much the notes support the scores.")


Tier = Literal["pursue", "maybe", "skip", "error"]


class BuyerScore(BaseModel):
    """The final, ranked result for one buyer. The total and tier are computed in code, not by the LLM."""

    buyer: str
    total: int
    tier: Tier
    provider: str
    assessment: Assessment | None = None
    error: str | None = None
    sources: list[Source] = []
