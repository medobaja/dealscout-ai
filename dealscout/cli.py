"""Command line: dealscout <company.json> <buyers.csv> [--provider gemini|claude] [--out DIR]"""

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from .io import load_buyers, load_company, render_report
from .llm import LLMError, make_llm
from .scorer import score_all


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(prog="dealscout", description="Score potential buyers for a company with an LLM.")
    parser.add_argument("company", help="JSON file describing the company for sale")
    parser.add_argument("buyers", help="CSV file with name, website, notes columns")
    parser.add_argument("--provider", choices=["gemini", "claude"], help="defaults to DEALSCOUT_PROVIDER or gemini")
    parser.add_argument("--out", default="out", help="folder for scores.json and report.md (default: out)")
    args = parser.parse_args(argv)

    company = load_company(args.company)
    buyers = load_buyers(args.buyers)
    try:
        llm = make_llm(args.provider)
    except LLMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"Scoring {len(buyers)} buyers for {company.name} with {llm.name}...")
    results = score_all(llm, company, buyers)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.json").write_text(json.dumps([r.model_dump() for r in results], indent=2), encoding="utf-8")
    (out / "report.md").write_text(render_report(company, results), encoding="utf-8")

    for rank, r in enumerate(results, 1):
        print(f"{rank:>2}. {r.buyer:<34} {r.total:>3}  {r.tier}")
    print(f"Saved {out / 'report.md'} and {out / 'scores.json'}")
    return 1 if results and all(r.tier == "error" for r in results) else 0
