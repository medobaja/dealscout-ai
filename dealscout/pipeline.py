"""One run end to end: optional research -> parallel scoring -> save -> notify. Shared by the CLI and the web app."""

from .models import Buyer, BuyerScore, Company
from .notify import notify, summary
from .research import Researcher, research_all
from .scorer import LLM, score_all
from .store import Store


def run_pipeline(
    company: Company, buyers: list[Buyer], llm: LLM, store: Store, research: bool = False, workers: int = 4
) -> tuple[int, list[BuyerScore]]:
    if research:
        buyers = research_all(Researcher(), buyers, workers)
    results = score_all(llm, company, buyers, workers)
    run_id = store.save_run(company, results)
    notify(summary(company.name, run_id, store.results(run_id)))
    return run_id, results
