"""Command line.

  dealscout run COMPANY.json BUYERS.csv [--research] [--provider gemini|claude]
  dealscout review RUN_ID BUYER approve|edit|reject [--score N] [--note TEXT]
  dealscout report [RUN_ID] [--out DIR]
  dealscout runs
"""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from .evals import load_cases, render_eval, run_eval
from .io import load_buyers, load_company, render_report
from .llm import LLMError, make_llm
from .pipeline import run_pipeline
from .store import ReviewError, Store


def _run(args, store: Store) -> int:
    company = load_company(args.company)
    buyers = load_buyers(args.buyers)
    llm = make_llm(args.provider)
    steps = "Researching and scoring" if args.research else "Scoring"
    print(f"{steps} {len(buyers)} buyers for {company.name} with {llm.name}...")
    run_id, results = run_pipeline(company, buyers, llm, store, research=args.research)
    for rank, r in enumerate(results, 1):
        print(f"{rank:>2}. {r.buyer:<34} {r.total:>3}  {r.tier}")
    print(f"Saved as run {run_id}. Review with: dealscout review {run_id} \"<buyer>\" approve|edit|reject")
    return 1 if results and all(r.tier == "error" for r in results) else 0


def _review(args, store: Store) -> int:
    row = store.review(args.run_id, args.buyer, args.action, score=args.score, note=args.note)
    print(f"{row.score.buyer}: {row.status}, final score {row.effective_total} ({row.effective_tier})")
    return 0


def _report(args, store: Store) -> int:
    run_id = args.run_id or store.latest_run_id()
    if run_id is None:
        raise ReviewError("No runs yet. Start with: dealscout run COMPANY.json BUYERS.csv")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "report.md"
    path.write_text(render_report(store.company(run_id), store.results(run_id), run_id), encoding="utf-8")
    print(f"Saved {path}")
    return 0


def _eval(args, store: Store) -> int:
    llm = make_llm(args.provider)
    cases = load_cases(args.cases)
    print(f"Scoring {len(cases)} golden buyers {args.repeat} times with {llm.name}...")
    report = run_eval(llm, load_company(args.company), cases, repeats=args.repeat)
    text = render_eval(report, llm.name, args.repeat)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


def _runs(args, store: Store) -> int:
    for run_id, created, name, buyers, pending in store.runs():
        print(f"run {run_id}  {created}  {name}: {buyers} buyers, {pending} waiting for review")
    return 0


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252, which cannot print ✅
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="dealscout", description="Research and score potential buyers, then review them.")
    parser.add_argument("--db", default="dealscout.db", help="SQLite file (default: dealscout.db)")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="research and score buyers, save the run")
    run.add_argument("company", help="JSON file describing the company for sale")
    run.add_argument("buyers", help="CSV file with name, website, notes columns")
    run.add_argument("--research", action="store_true", help="add Wikipedia and Google News research to each buyer")
    run.add_argument("--provider", choices=["gemini", "claude"], help="defaults to DEALSCOUT_PROVIDER or gemini")
    run.set_defaults(handler=_run)

    review = sub.add_parser("review", help="approve, edit or reject one buyer's score")
    review.add_argument("run_id", type=int)
    review.add_argument("buyer")
    review.add_argument("action", choices=["approve", "edit", "reject"])
    review.add_argument("--score", type=int, help="new score (needed for edit)")
    review.add_argument("--note", default="", help="why (needed for edit)")
    review.set_defaults(handler=_review)

    report = sub.add_parser("report", help="write the Markdown report for a run")
    report.add_argument("run_id", type=int, nargs="?", help="defaults to the latest run")
    report.add_argument("--out", default="out")
    report.set_defaults(handler=_report)

    runs = sub.add_parser("runs", help="list saved runs")
    runs.set_defaults(handler=_runs)

    ev = sub.add_parser("eval", help="measure scoring quality on the golden set")
    ev.add_argument("--cases", default="evals/golden.csv")
    ev.add_argument("--company", default="examples/company.json")
    ev.add_argument("--repeat", type=int, default=3, help="runs per buyer, to measure consistency (default 3)")
    ev.add_argument("--provider", choices=["gemini", "claude"])
    ev.add_argument("--out", default="evals/results.md")
    ev.set_defaults(handler=_eval)

    # --db also works after the subcommand
    for p in (run, review, report, runs, ev):
        p.add_argument("--db", default=argparse.SUPPRESS)

    args = parser.parse_args(argv)
    try:
        return args.handler(args, Store(args.db))
    except (LLMError, ReviewError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
