"""One run end to end: optional research -> parallel scoring -> save -> notify. Shared by the CLI and the web app."""

from collections.abc import Callable

from .models import Buyer, BuyerScore, Company
from .notify import notify, summary
from .research import Researcher, research_all
from .scorer import LLM, score_all
from .store import Store


def run_pipeline(
    company: Company,
    buyers: list[Buyer],
    llm: LLM,
    store: Store,
    research: bool = False,
    workers: int = 4,
    progress: Callable[[str], None] = lambda step: None,  # the web app shows each step as it starts
) -> tuple[int, list[BuyerScore]]:
    if research:
        progress(f"Searching Wikipedia and Google News for {len(buyers)} buyers")
        buyers = research_all(Researcher(), buyers, workers)
    progress(f"Scoring each buyer with {llm.name}")
    results = score_all(llm, company, buyers, workers)
    progress("Saving the run")
    run_id = store.save_run(company, results)
    notify(summary(company.name, run_id, store.results(run_id)))
    return run_id, results
