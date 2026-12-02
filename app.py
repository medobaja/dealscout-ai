"""DealScout review desk: start a run, read the ranking, then approve, reject or re-score every buyer.

Run it with:  uv run streamlit run app.py
"""

import base64
import os
import tempfile
from html import escape
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from dealscout import ui
from dealscout.io import load_buyers, load_company, render_report
from dealscout.llm import LLMError, make_llm
from dealscout.models import Company
from dealscout.notify import notify, summary
from dealscout.pipeline import run_pipeline
from dealscout.store import ReviewError, Reviewed, Store

APP_CSS = """<style>
.lede { color: #5B6578; margin: -.4rem 0 .4rem; max-width: 72ch; }
.brand { display: flex; align-items: center; gap: .75rem; }
.brand img { display: block; width: 44px; height: 44px; flex: none; }
.brand b { display: block; font-family: 'Newsreader', serif; font-size: 1.7rem; font-weight: 600; color: #E8EDE8; }
.brand div span { display: block; font-size: .85rem; color: #A9B4C8; margin-top: .1rem; }
.empty-state { padding: 2rem 0; color: #5B6578; max-width: 60ch; }
</style>"""
EXAMPLES = Path(__file__).parent / "examples"
BRAND = Path(__file__).parent / "docs" / "brand"
# st.html strips inline <svg>, so the sidebar symbol goes in as an image
SYMBOL = "data:image/svg+xml;base64," + base64.b64encode((BRAND / "symbol-on-dark.svg").read_bytes()).decode()

load_dotenv()
st.set_page_config(page_title="DealScout", page_icon=str(BRAND / "favicon.svg"), layout="wide")
st.markdown(ui.CSS + APP_CSS, unsafe_allow_html=True)  # page-wide CSS; trusted, written by us


@st.cache_resource
def get_store(path: str) -> Store:
    return Store(path)


store = get_store(os.getenv("DEALSCOUT_DB", "dealscout.db"))


def html(markup: str) -> None:
    """Render trusted markup from dealscout.ui. Bars and figures animate only on the first render of a run."""
    animate = "ds-anim" if st.session_state.get("animate", True) else ""
    st.html(f'<div class="{animate}">{markup}</div>')


def flash(message: str, icon: str) -> None:
    """Queue a toast that survives the rerun after an action."""
    st.session_state.flash = (message, icon)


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
    with st.status(f"Running DealScout for {company.name}", expanded=True) as status:
        run_id, results = run_pipeline(company, buyers, llm, store, research=research, progress=st.write)
        failed = sum(r.tier == "error" for r in results)
        status.update(label=f"Run {run_id} is ready" + (f", {failed} buyers could not be scored" if failed else ""), state="complete")
    st.session_state.run_id = run_id
    st.session_state.animate = True
    flash(f"Run {run_id} is ready", "🔎")
    st.rerun()


def decide(run_id: int, buyer: str, action: str, score: int | None = None, note: str = "") -> None:
    try:
        store.review(run_id, buyer, action, score=score, note=note)
    except ReviewError as exc:
        st.error(str(exc))
        return
    messages = {"approve": (f"{buyer} approved", "✅"), "reject": (f"{buyer} rejected", "🚫"), "edit": (f"{buyer} score set to {score}", "✏️")}
    flash(*messages[action])
    st.rerun()


def buyer_card(run_id: int, r: Reviewed, where: str) -> None:
    """One buyer: score breakdown, reasons and sources on the left, the decision on the right."""
    buyer = r.score.buyer
    key = f"{run_id}-{buyer}"
    with st.container(border=where == "queue"):
        html(ui.buyer_header(r))
        details, decision = st.columns([3, 2], gap="large")
        with details:
            html(ui.buyer_details(r))
        with decision:
            st.markdown("**Your decision**")
            approve, reject = st.columns(2)
            if approve.button("Approve", key=f"{where}-approve-{key}", type="primary", disabled=r.score.tier == "error", width="stretch"):
                decide(run_id, buyer, "approve")
            if reject.button("Reject", key=f"{where}-reject-{key}", width="stretch"):
                decide(run_id, buyer, "reject")
            with st.form(key=f"{where}-edit-{key}", border=False):
                score = st.slider("Or set your own score", 0, 100, value=r.effective_total, key=f"{where}-slider-{key}")
                note = st.text_input("Reason", placeholder="Why you changed it (required)", key=f"{where}-note-{key}")
                if st.form_submit_button("Save new score", key=f"{where}-save-{key}", width="stretch"):
                    decide(run_id, buyer, "edit", score=score, note=note)


# ---------- toasts from the last action ----------
if "flash" in st.session_state:
    message, icon = st.session_state.pop("flash")
    st.toast(message, icon=icon)

# ---------- sidebar: open a run or start one ----------
runs = store.runs()
run_id = None
with st.sidebar:
    st.html(f'<div class="brand"><img src="{SYMBOL}" alt="">'
            '<div><b>DealScout</b><span>Buyer research, scored by AI and decided by you</span></div></div>')
    if runs:
        ids = [r[0] for r in runs]
        labels = {r[0]: f"Run {r[0]}: {r[2]}, {r[4]} to review" for r in runs}
        current = st.session_state.get("run_id", ids[0])
        run_id = st.selectbox("Open a run", ids, index=ids.index(current) if current in ids else 0, format_func=labels.get)
        if st.session_state.get("shown_run") != run_id:  # switching runs replays the opening animation
            st.session_state.animate = True
            st.session_state.shown_run = run_id
    st.divider()
    with st.expander("Start a new run", expanded=not runs):
        company_file = st.file_uploader("Company for sale (JSON)", type="json")
        buyers_file = st.file_uploader("Buyers (CSV with name, website, notes)", type="csv")
        st.caption("Leave both empty to try the example: a fleet-software company and five real buyers.")
        research = st.checkbox("Search the web for each buyer", value=True)
        if st.button("Run DealScout", type="primary", width="stretch"):
            start_run(company_file, buyers_file, research)

if run_id is None:
    st.title("DealScout")
    st.html(
        '<div class="empty-state"><p>DealScout researches the companies that might buy a business, scores each one, '
        "and waits for your decision before anything goes on the shortlist.</p>"
        "<p>Open <b>Start a new run</b> in the sidebar and press <b>Run DealScout</b> to try it with the example.</p></div>"
    )
    st.stop()

# ---------- main: one run ----------
company = store.company(run_id)
rows = store.results(run_id)
pending = [r for r in rows if r.status == "pending"]
provider = rows[0].score.provider if rows else "-"

st.title(company.name)
context = ", ".join(filter(None, [company.industry, company.region]))
html(f'<p class="lede">{escape(context)}. Run {run_id}, scored with {escape(provider)}.</p>{ui.overview(rows)}{ui.shortlist_line(rows)}')

st.subheader("Ranking")
html(ui.leaderboard(rows))

queue_tab, all_tab, report_tab = st.tabs([f"Review queue ({len(pending)})", "All buyers", "Report"])
with queue_tab:
    if not pending:
        st.html('<p class="empty-state">Every buyer has a decision. Download the report, or start a new run from the sidebar.</p>')
    for r in pending:
        buyer_card(run_id, r, "queue")
with all_tab:
    for rank, r in enumerate(rows, 1):
        title = f"{rank}. {r.score.buyer}: {r.effective_total}/100, {ui.TIER_LABEL[r.effective_tier]}, {ui.STATUS_LABEL[r.status]}"
        with st.expander(title):
            buyer_card(run_id, r, "all")
with report_tab:
    markdown = render_report(company, rows, run_id)
    left, right = st.columns(2)
    left.download_button("Download report", markdown, file_name=f"dealscout-run-{run_id}.md", type="primary", width="stretch")
    if os.getenv("DEALSCOUT_WEBHOOK_URL"):
        if right.button("Send summary to Slack", width="stretch"):
            sent = notify(summary(company.name, run_id, rows))
            flash("Summary sent to Slack" if sent else "Slack did not accept the summary. Check DEALSCOUT_WEBHOOK_URL.", "📣" if sent else "⚠️")
            st.rerun()
    else:
        right.caption("Set DEALSCOUT_WEBHOOK_URL in .env to send summaries to Slack.")
    with st.container(border=True, height=560):
        st.markdown(markdown)

st.session_state.animate = False  # later reruns (after a decision) stay still; the toast shows what changed
