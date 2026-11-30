"""DealScout review screen: start a run, then approve, edit or reject every buyer.

Run it with:  uv run streamlit run app.py
"""

import os
import tempfile
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from dealscout.io import load_buyers, load_company, render_report
from dealscout.llm import LLMError, make_llm
from dealscout.models import Company
from dealscout.notify import notify, summary
from dealscout.pipeline import run_pipeline
from dealscout.store import ReviewError, Reviewed, Store, shortlist

load_dotenv()
st.set_page_config(page_title="DealScout AI", page_icon="🔎", layout="wide")

EXAMPLES = Path(__file__).parent / "examples"
BADGE = {"pursue": "🟢", "maybe": "🟡", "skip": "⚪", "rejected": "🔴", "error": "⚠️"}


@st.cache_resource
def get_store(path: str) -> Store:
    return Store(path)


store = get_store(os.getenv("DEALSCOUT_DB", "dealscout.db"))


def start_run(company_file, buyers_file, research: bool) -> None:
    company = Company.model_validate_json(company_file.getvalue()) if company_file else load_company(EXAMPLES / "company.json")
    if buyers_file:
        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as f:
            f.write(buyers_file.getvalue())
        buyers = load_buyers(f.name)
        os.unlink(f.name)
    else:
        buyers = load_buyers(EXAMPLES / "buyers_real.csv")
    try:
        llm = make_llm()
    except LLMError as exc:
        st.error(str(exc))
        return
    steps = "Researching and scoring" if research else "Scoring"
    with st.spinner(f"{steps} {len(buyers)} buyers for {company.name}..."):
        run_id, _ = run_pipeline(company, buyers, llm, store, research=research)
    st.session_state.run_id = run_id
    st.rerun()


def review(run_id: int, buyer: str, action: str, score: int | None = None, note: str = "") -> None:
    try:
        store.review(run_id, buyer, action, score=score, note=note)
    except ReviewError as exc:
        st.error(str(exc))
        return
    st.rerun()


def buyer_panel(run_id: int, r: Reviewed) -> None:
    s = r.score
    details, decision = st.columns([3, 2], gap="large")
    with details:
        if s.assessment is None:
            st.warning(f"Could not score this buyer: {s.error}")
        else:
            sub = s.assessment.sub_scores
            cols = st.columns(4)
            cols[0].metric("Strategic fit", f"{sub.strategic_fit}/40")
            cols[1].metric("Money", f"{sub.financial_capacity}/25")
            cols[2].metric("Appetite", f"{sub.acquisition_appetite}/20")
            cols[3].metric("Timing", f"{sub.timing_signals}/15")
            st.caption(f"AI confidence: {s.assessment.confidence} · model: {s.provider}")
            for heading, items in [("Why", s.assessment.reasons), ("Risks", s.assessment.risks), ("Evidence", s.assessment.evidence)]:
                if items:
                    st.markdown(f"**{heading}**\n" + "\n".join(f"- {item}" for item in items))
        if s.sources:
            st.markdown("**Sources**\n" + "\n".join(f"- [{src.title}]({src.url})" for src in s.sources[:8]))
    with decision:
        st.markdown("**Your review**")
        if r.status != "pending":
            st.info(f"{r.status.capitalize()}" + (f": {r.note}" if r.note else ""))
        approve, reject = st.columns(2)
        if approve.button("✅ Approve", key=f"approve-{run_id}-{s.buyer}", disabled=s.tier == "error", use_container_width=True):
            review(run_id, s.buyer, "approve")
        if reject.button("❌ Reject", key=f"reject-{run_id}-{s.buyer}", use_container_width=True):
            review(run_id, s.buyer, "reject")
        with st.form(key=f"edit-{run_id}-{s.buyer}", border=True):
            score = st.number_input("Your score", min_value=0, max_value=100, value=r.effective_total)
            note = st.text_input("Why? (required for an edit)")
            if st.form_submit_button("✏️ Save edit", use_container_width=True):
                review(run_id, s.buyer, "edit", score=int(score), note=note)


# ---------- sidebar: new run + pick a run ----------
runs = store.runs()
with st.sidebar:
    st.title("🔎 DealScout AI")
    st.caption("Researches potential buyers, scores them with an LLM, and keeps a human in the loop.")
    with st.expander("➕ New run", expanded=not runs):
        company_file = st.file_uploader("Company (JSON)", type="json")
        buyers_file = st.file_uploader("Buyers (CSV: name, website, notes)", type="csv")
        st.caption("Leave both empty to try the example: a fleet-software company and 5 real buyers.")
        research = st.checkbox("Research buyers on the web (Wikipedia + Google News)", value=True)
        if st.button("Run DealScout", type="primary", use_container_width=True):
            start_run(company_file, buyers_file, research)
    if runs:
        ids = [r[0] for r in runs]
        labels = {r[0]: f"Run {r[0]} · {r[2]} · {r[4]} to review" for r in runs}
        current = st.session_state.get("run_id", ids[0])
        run_id = st.selectbox("Saved runs", ids, index=ids.index(current) if current in ids else 0, format_func=labels.get)

if not runs:
    st.info("No runs yet. Open **New run** in the sidebar and press **Run DealScout**.")
    st.stop()

# ---------- main: one run ----------
company = store.company(run_id)
rows = store.results(run_id)
approved = shortlist(rows)
pending = sum(r.status == "pending" for r in rows)

st.header(f"{company.name}: buyer shortlist")
st.caption(" · ".join(filter(None, [f"Run {run_id}", company.industry, company.region])))
m = st.columns(4)
m[0].metric("Buyers scored", len(rows))
m[1].metric("Waiting for review", pending)
m[2].metric("Approved shortlist", len(approved))
m[3].metric("Best final score", max((r.effective_total for r in rows), default=0))
if approved:
    st.success("Approved shortlist: " + ", ".join(approved))

st.dataframe(
    [
        {
            "Buyer": r.score.buyer,
            "AI score": r.score.total,
            "Final": "—" if r.final_total is None else str(r.final_total),
            "Tier": f"{BADGE.get(r.effective_tier, '')} {r.effective_tier}",
            "Review": r.status,
        }
        for r in rows
    ],
    hide_index=True,
    use_container_width=True,
)

for r in rows:
    title = f"{BADGE.get(r.effective_tier, '')} {r.score.buyer} · {r.effective_total}/100 · {r.effective_tier} · {r.status}"
    with st.expander(title, expanded=r.status == "pending"):
        buyer_panel(run_id, r)

st.divider()
left, right = st.columns(2)
left.download_button(
    "⬇️ Download report (Markdown)",
    render_report(company, rows, run_id),
    file_name=f"dealscout-run-{run_id}.md",
    use_container_width=True,
)
if os.getenv("DEALSCOUT_WEBHOOK_URL"):
    if right.button("📣 Send summary to Slack", use_container_width=True):
        if notify(summary(company.name, run_id, rows)):
            right.success("Sent.")
        else:
            right.error("The webhook did not accept the message.")
else:
    right.caption("Set DEALSCOUT_WEBHOOK_URL to send summaries to Slack.")
