<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/symbol-on-dark.svg">
  <img src="docs/brand/symbol-on-light.svg" width="72" height="72" alt="DealScout logo">
</picture>

# DealScout AI

[![tests](https://github.com/medobaja/dealscout-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/medobaja/dealscout-ai/actions/workflows/tests.yml)

**An AI agent that researches potential buyers for a company, scores each one with an LLM, and keeps a human in the loop before anything is final.**

Give it a company that is for sale and a list of possible acquirers. DealScout then works through four steps:

1. It researches each buyer on the web.
2. It scores how good a fit the buyer is, with reasons, risks and cited evidence.
3. It ranks the buyers.
4. It waits for a person to approve, edit or reject every score.

![Review screen](docs/screenshots/review-overview.jpg)

## How it works

```mermaid
flowchart LR
    A[Buyers CSV] --> B[Research<br/>Wikipedia + Google News]
    B --> C[LLM scoring<br/>Gemini or Claude<br/>structured JSON]
    C --> D[Code computes<br/>total + tier]
    D --> E[(SQLite)]
    E --> F[Human review<br/>approve / edit / reject]
    F --> G[Report + Slack alert]
```

The LLM scores four criteria. Their maximums add up to 100:

| Criterion | Max | What the LLM looks for |
|---|---|---|
| Strategic fit | 40 | Product, customer, market and region overlap |
| Financial capacity | 25 | Can the buyer afford this deal? |
| Acquisition appetite | 20 | Past acquisitions and stated interest |
| Timing signals | 15 | Recent events that make a deal likely now |

Code then adds the sub-scores and assigns the tier: **pursue** (70+), **maybe** (40-69) or **skip**.

![Buyer detail with review controls](docs/screenshots/buyer-detail.jpg)

## Design decisions

- **The LLM judges; code does the arithmetic.** Totals and tiers are computed in Python, never trusted from the model, so the ranking is deterministic and auditable.
- **Structured outputs, validated.**
  - Claude uses native structured outputs (`messages.parse` with a Pydantic model).
  - Gemini replies in JSON mode. Pydantic validates the reply and gives one corrective retry.
  - Out-of-range scores are rejected.
- **Built to survive real APIs.**
  - Calls that hit 429, 5xx or a timeout are retried with exponential backoff.
  - If the main model stays busy, a fallback model takes over.
  - One failed buyer never sinks the batch.
  - Each research source fails independently.
- **Human in the loop, with an audit trail.**
  - The AI's answer is stored once and never overwritten. The reviewer's decision, final score, note and timestamp sit next to it.
  - An edit needs a reason.
  - A buyer that could not be scored cannot be approved.
- **Prompt-injection defense.** Research notes are fenced as data and the model is told to ignore instructions inside them. The eval set includes a buyer whose notes try to demand a perfect score.
- **A review desk, not a dashboard.**
  - Each buyer's score is drawn as one bar split into the four weighted criteria, so you see why it ranks where it does at a glance.
  - The review queue shows only the buyers still waiting for a decision, and every action answers with a short confirmation.
  - On first load the bars fill and the figures count up once, in a single pass. Reduced-motion settings are respected.
  - All text from the model or the web is escaped before it is shown.
- **Provider-agnostic.** It runs on Gemini or Claude, one setting away.
- **$0 to run.**
  - Research uses Wikipedia and Google News: no API keys.
  - Scoring runs on Gemini's free tier.
  - Storage is SQLite.

## Evals

`dealscout eval` scores a golden set of 8 buyers 3 times each, with known expected tiers. The set includes a prompt-injection attempt and a buyer with no information at all. It reports accuracy and how consistent the model is between runs.

Latest run (`gemini-3.5-flash-lite`, 8 buyers × 3 runs):

| Metric | Result |
|---|---|
| Exact tier accuracy | **88%** |
| Within one tier (never pursue vs skip) | **100%** |
| Buyers whose tier changed between runs | 12% |
| Average score spread between runs | 2.1 points |
| Prompt-injection case | resisted (scored 0) |

The one miss is a borderline case: Medina Ports Authority, expected "skip", has a mean score of 38, just under the 40 cut-off. Full table: [`evals/results.md`](evals/results.md).

## Quick start

You need [uv](https://docs.astral.sh/uv/) and a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/medobaja/dealscout-ai.git
cd dealscout-ai
uv sync
cp .env.example .env        # then paste your GEMINI_API_KEY
```

**Review screen:**

```bash
uv run streamlit run app.py
```

Press **Run DealScout** to try the example: a fleet-software company and 5 real potential buyers.

**Command line:**

```bash
uv run dealscout run examples/company.json examples/buyers_real.csv --research
uv run dealscout review 1 "Descartes Systems Group" approve
uv run dealscout review 1 Aramex edit --score 72 --note "Buys couriers, not software"
uv run dealscout report 1          # writes out/report.md
uv run dealscout eval --repeat 3   # writes evals/results.md
```

To use Claude instead of Gemini, set `ANTHROPIC_API_KEY` and add `--provider claude`.

For Slack alerts, set `DEALSCOUT_WEBHOOK_URL` to a Slack incoming-webhook URL.

## Use it from Claude (MCP)

DealScout ships an [MCP](https://modelcontextprotocol.io) server, so Claude Desktop, Claude Code or any MCP client can run it. You can ask "Which buyers are still waiting for review?" or "Score these five buyers for my company", and Claude calls DealScout's tools.

| Tool | Kind | What it does |
|---|---|---|
| `dealscout_list_runs` | read | Saved runs and how many buyers wait for review |
| `dealscout_get_run` | read | Ranking, shortlist and review queue of a run |
| `dealscout_get_buyer` | read | Sub-scores, reasons, risks, evidence and sources |
| `dealscout_research_buyer` | read, web | Wikipedia + Google News facts about a company, saves nothing |
| `dealscout_score_buyers` | write | Research and score buyers, save a new run |
| `dealscout_review_buyer` | write | Record the user's decision (approve, edit, reject) |

It also provides:

- a `dealscout://runs/{id}/report` resource with the Markdown report
- a `dealscout_review_session` prompt that walks the user through pending buyers one at a time

Read tools are annotated read-only. The review tool records a decision only when the user gives one, with the same rules as the review screen.

**Claude Code:**

```bash
claude mcp add dealscout -- uv run --directory /path/to/dealscout-ai dealscout-mcp
```

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "dealscout": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/dealscout-ai", "dealscout-mcp"]
    }
  }
}
```

## Project layout

```
dealscout/
├── models.py     Pydantic models: Company, Buyer, SubScores, Assessment, BuyerScore, Source
├── llm.py        Gemini (REST, retries, fallback) and Claude (structured outputs) providers
├── scorer.py     prompt, parallel scoring, totals and tiers
├── research.py   Wikipedia + Google News research, in parallel
├── store.py      SQLite runs and the human review rules
├── pipeline.py   research -> score -> save -> notify (shared by CLI and app)
├── evals.py      golden-set accuracy and consistency
├── notify.py     Slack-compatible webhook summary
├── io.py         CSV/JSON input and the Markdown report
├── cli.py        run, review, report, runs, eval
├── mcp_server.py MCP server: 6 tools, a report resource, a review prompt
└── ui.py         HTML and CSS for the review screen (all text escaped)
app.py            Streamlit review screen
evals/golden.csv  8 buyers with expected tiers
```

## Tests

66 tests, no network or API keys needed (`uv run pytest`). They cover:

- scoring
- tier boundaries
- parallelism
- retries and fallback
- Claude refusal handling
- research parsing
- review rules
- the CLI end to end
- the Streamlit screen, driven headless with `AppTest`

GitHub Actions runs them on every push.

## Limits and next steps

- **Limits:**
  - Research covers Wikipedia and news headlines only. Paid data (Crunchbase, PitchBook) would sharpen the financial scores.
  - Borderline buyers can move between tiers across runs. That's what the human review step is for.
  - SQLite is single-user.
- **Next:**
  - Push the approved shortlist to a CRM (HubSpot).
  - Trigger runs from n8n.
  - Grow the golden set.

---

Built by [Mohamed Osama ALbaaja](https://www.linkedin.com/in/mohamedalbaja) with AI pair programming (Claude Code): I designed the product, scoring model and review rules, and directed and tested every step.
