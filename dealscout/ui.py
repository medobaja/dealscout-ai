"""HTML pieces for the review screen. Every value that comes from the LLM, a web page or a user is escaped."""

from html import escape

from .store import Reviewed, shortlist

# The four scoring criteria, in order, with their weight out of 100.
SEGMENTS = [
    ("strategic_fit", "Strategic fit", 40),
    ("financial_capacity", "Money", 25),
    ("acquisition_appetite", "Appetite", 20),
    ("timing_signals", "Timing", 15),
]
TIER_LABEL = {"pursue": "Pursue", "maybe": "Maybe", "skip": "Skip", "rejected": "Rejected", "error": "Not scored"}
STATUS_LABEL = {"pending": "Waiting for you", "approved": "Approved", "edited": "Score changed", "rejected": "Rejected"}


def safe_url(url: str) -> str | None:
    """Only http(s) links become clickable; anything else (javascript:, data:) is shown as text."""
    return url if url.startswith(("https://", "http://")) else None


def number(value: int, row: int = 0) -> str:
    """A figure that counts up from 0 on the first render (CSS only). Screen readers get the value directly."""
    return f'<span class="num" style="--to:{int(value)};--row:{row}" role="img" aria-label="{int(value)}"></span>'


def score_bar(r: Reviewed, row: int = 0) -> str:
    """The segmented 100-point bar: four sections sized by weight, each filled by the points the buyer earned."""
    a = r.score.assessment
    parts, spoken = [], []
    for i, (field, label, maximum) in enumerate(SEGMENTS):
        got = getattr(a.sub_scores, field) if a else 0
        spoken.append(f"{label} {got} of {maximum}")
        parts.append(
            f'<span class="seg s{i}" style="flex:{maximum}" title="{label}: {got} of {maximum}">'
            f'<i style="width:{got / maximum * 100:.0f}%;--row:{row};--seg:{i}"></i></span>'
        )
    return f'<div class="bar" role="img" aria-label="{escape(", ".join(spoken))}">{"".join(parts)}</div>'


def pills(r: Reviewed) -> str:
    tier, status = r.effective_tier, r.status
    return (
        f'<span class="pill tier-{tier}">{TIER_LABEL.get(tier, tier)}</span>'
        f'<span class="pill st-{status}">{STATUS_LABEL.get(status, status)}</span>'
    )


def legend() -> str:
    keys = "".join(f'<span class="key s{i}"><i></i>{label} {maximum}</span>' for i, (_, label, maximum) in enumerate(SEGMENTS))
    return f'<div class="legend">{keys}</div>'


def overview(rows: list[Reviewed]) -> str:
    """Four plain figures and a progress line for how many decisions are done."""
    total = len(rows)
    pending = sum(r.status == "pending" for r in rows)
    decided = total - pending
    best = max((r.effective_total for r in rows), default=0)
    figures = [("Buyers scored", total), ("Waiting for you", pending), ("On the shortlist", len(shortlist(rows))), ("Best final score", best)]
    cells = "".join(f'<div class="fig">{number(v, i)}<span class="lbl">{label}</span></div>' for i, (label, v) in enumerate(figures))
    share = decided / total * 100 if total else 0
    return (
        f'<div class="strip">{cells}</div>'
        f'<div class="progress" role="progressbar" aria-valuemin="0" aria-valuemax="{total}" aria-valuenow="{decided}">'
        f'<span style="width:{share:.0f}%"></span></div>'
        f'<p class="progress-note">{decided} of {total} decisions made</p>'
    )


def shortlist_line(rows: list[Reviewed]) -> str:
    names = shortlist(rows)
    if not names:
        return '<p class="shortlist empty">Nobody is on the shortlist yet. Approve a buyer to add them.</p>'
    return '<p class="shortlist">Shortlist: ' + ", ".join(f"<b>{escape(n)}</b>" for n in names) + "</p>"


def leaderboard(rows: list[Reviewed]) -> str:
    head = '<div class="lb-head"><span>Rank</span><span>Buyer</span><span>Score breakdown</span><span>Score</span><span>Tier and decision</span></div>'
    body = []
    for i, r in enumerate(rows):
        s = r.score
        note = f"AI confidence {s.assessment.confidence}" if s.assessment else "Could not be scored"
        body.append(
            f'<div class="lb-row">'
            f'<span class="rank">{i + 1}</span>'
            f'<span class="who"><b>{escape(s.buyer)}</b><small>{note}</small></span>'
            f"{score_bar(r, i)}"
            f'<span class="total">{number(r.effective_total, i)}</span>'
            f'<span class="tags">{pills(r)}</span>'
            f"</div>"
        )
    return f'<div class="lb">{legend()}{head}{"".join(body)}</div>'


def buyer_header(r: Reviewed) -> str:
    s = r.score
    figures = ""
    if s.assessment:
        sub = s.assessment.sub_scores
        figures = "".join(
            f'<span class="sub s{i}"><b>{getattr(sub, field)}</b>/{maximum} {label}</span>'
            for i, (field, label, maximum) in enumerate(SEGMENTS)
        )
    return (
        f'<div class="card-head"><div class="card-title"><h3>{escape(s.buyer)}</h3>{pills(r)}</div>'
        f'<div class="card-score">{number(r.effective_total)}<small>/100</small></div></div>'
        f"{score_bar(r)}<div class='subs'>{figures}</div>"
    )


def buyer_details(r: Reviewed) -> str:
    s = r.score
    if s.assessment is None:
        return f'<p class="warn">This buyer could not be scored: {escape(s.error or "unknown error")}</p>'
    out = []
    if r.note:
        out.append(f'<p class="note"><b>Your note:</b> {escape(r.note)}</p>')
    for heading, items in [("Why it fits", s.assessment.reasons), ("Risks", s.assessment.risks), ("Evidence", s.assessment.evidence)]:
        if items:
            out.append(f"<h4>{heading}</h4><ul>" + "".join(f"<li>{escape(x)}</li>" for x in items) + "</ul>")
    if s.sources:
        links = []
        for src in s.sources[:8]:
            url = safe_url(src.url)
            title = escape(src.title)
            links.append(f'<li><a href="{escape(url)}" target="_blank" rel="noopener">{title}</a></li>' if url else f"<li>{title}</li>")
        out.append("<h4>Sources</h4><ul class='sources'>" + "".join(links) + "</ul>")
    return '<div class="details">' + "".join(out) + "</div>"


CSS = """
<style>
:root {
  --ink: #14213D; --paper: #F5F7F4; --line: #D5DDD5; --muted: #5B6578;
  --green: #1F6F5C; --steel: #2F5D8A; --brass: #B08D3C; --violet: #7A5C99; --brick: #A23B3B;
}
.s0 { --c: var(--green); } .s1 { --c: var(--steel); } .s2 { --c: var(--brass); } .s3 { --c: var(--violet); }

/* figures that count up */
@property --n { syntax: '<integer>'; inherits: false; initial-value: 0; }
.num { --n: var(--to); counter-reset: n var(--n); font-variant-numeric: tabular-nums; }
.num::after { content: counter(n); }

/* overview strip */
.strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border-top: 2px solid var(--ink); border-bottom: 1px solid var(--line); margin: .5rem 0 1rem; }
.fig { padding: .9rem 1rem .8rem 0; display: flex; flex-direction: column; gap: .15rem; }
.fig + .fig { padding-left: 1rem; border-left: 1px solid var(--line); }
.fig .num { font-size: 2.1rem; font-weight: 600; line-height: 1.1; color: var(--ink); }
.fig .lbl { font-size: .85rem; color: var(--muted); }
.progress { height: 6px; background: #E3E8E3; border-radius: 3px; overflow: hidden; }
.progress span { display: block; height: 100%; background: var(--green); border-radius: 3px; transition: width .4s ease-out; }
.progress-note { font-size: .82rem; color: var(--muted); margin: .35rem 0 0; }
.shortlist { margin: 1rem 0 .25rem; padding: .6rem .9rem; border-left: 3px solid var(--green); background: #E6F0EC; color: var(--ink); }
.shortlist.empty { border-left-color: var(--line); background: transparent; color: var(--muted); }

/* the segmented score bar */
.bar { display: flex; gap: 3px; height: 12px; width: 100%; min-width: 140px; }
.seg { position: relative; background: color-mix(in srgb, var(--c) 14%, white); border-radius: 2px; overflow: hidden; }
.seg i { display: block; height: 100%; background: var(--c); transform-origin: left center; }
.legend { display: flex; flex-wrap: wrap; gap: .4rem 1.1rem; font-size: .8rem; color: var(--muted); margin-bottom: .6rem; }
.legend .key { display: inline-flex; align-items: center; gap: .35rem; }
.legend .key i { width: 10px; height: 10px; border-radius: 2px; background: var(--c); display: inline-block; }

/* leaderboard */
.lb-head, .lb-row { display: grid; grid-template-columns: 2.6rem minmax(9rem, 1.3fr) minmax(10rem, 2fr) 3.6rem minmax(12rem, 1.4fr); align-items: center; gap: 1rem; }
.lb-head { font-size: .78rem; color: var(--muted); padding: .3rem 0; border-bottom: 2px solid var(--ink); }
.lb-row { padding: .7rem 0; border-bottom: 1px solid var(--line); }
.lb-row .rank { font-family: 'Newsreader', serif; font-size: 1.3rem; color: var(--muted); }
.lb-row .who { display: flex; flex-direction: column; }
.lb-row .who b { font-weight: 600; color: var(--ink); }
.lb-row .who small { color: var(--muted); font-size: .78rem; }
.lb-row .total .num { font-size: 1.35rem; font-weight: 600; }
.tags { display: flex; flex-wrap: wrap; gap: .35rem; }

/* pills: tier and decision */
.pill { display: inline-block; font-size: .76rem; font-weight: 500; padding: .12rem .55rem; border-radius: 999px; border: 1px solid transparent; white-space: nowrap; }
.tier-pursue { background: #DCEDE6; color: #17594A; }
.tier-maybe { background: #F3EAD4; color: #7A5F1F; }
.tier-skip { background: #E8EBF0; color: #4A5468; }
.tier-rejected, .tier-error { background: #F4DEDE; color: #8A2F2F; }
.st-pending { border-color: var(--brass); color: #7A5F1F; }
.st-approved { border-color: var(--green); color: var(--green); }
.st-edited { border-color: var(--steel); color: var(--steel); }
.st-rejected { border-color: var(--brick); color: var(--brick); }

/* buyer card */
.card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; margin-bottom: .6rem; }
.card-title { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; }
.card-title h3 { margin: 0 .4rem 0 0; padding: 0; font-family: 'Newsreader', serif; font-size: 1.5rem; }
.card-score { font-size: 2rem; font-weight: 600; line-height: 1; white-space: nowrap; }
.card-score small { font-size: .9rem; color: var(--muted); font-weight: 400; margin-left: .15rem; }
.subs { display: flex; flex-wrap: wrap; gap: .3rem 1.2rem; margin: .5rem 0 .2rem; font-size: .85rem; color: var(--muted); }
.subs b { color: var(--c); font-size: 1rem; }
.details h4 { font-family: 'IBM Plex Sans', sans-serif; font-size: .9rem; font-weight: 600; margin: 1rem 0 .3rem; color: var(--ink); }
.details ul { margin: 0; padding-left: 1.1rem; max-width: 72ch; }
.details li { margin: .2rem 0; line-height: 1.5; }
.details .sources li { font-size: .85rem; }
.details a { color: var(--steel); text-decoration: none; border-bottom: 1px solid color-mix(in srgb, var(--steel) 35%, transparent); }
.details a:hover, .details a:focus-visible { color: var(--ink); border-bottom-color: var(--ink); }
.details .note { padding: .5rem .8rem; background: #EEF2F7; border-left: 3px solid var(--steel); }
.warn { color: var(--brick); }

/* the one orchestrated moment: on first load the bars fill and the figures count up, row by row */
.ds-anim .seg i { animation: ds-fill .7s cubic-bezier(.2, .7, .2, 1) both; animation-delay: calc(var(--row, 0) * 70ms + var(--seg, 0) * 90ms); }
.ds-anim .num { animation: ds-count .9s cubic-bezier(.2, .7, .2, 1) both; animation-delay: calc(var(--row, 0) * 70ms); }
@keyframes ds-fill { from { transform: scaleX(0); } }
@keyframes ds-count { from { --n: 0; } }
@media (prefers-reduced-motion: reduce) { .ds-anim .seg i, .ds-anim .num { animation: none; } .progress span { transition: none; } }

/* small screens: stack the leaderboard */
@media (max-width: 760px) {
  .strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .fig:nth-child(3) { border-left: 0; padding-left: 0; }
  .lb-head { display: none; }
  .lb-row { grid-template-columns: 2rem 1fr 3rem; }
  .lb-row .bar, .lb-row .tags { grid-column: 2 / 4; }
}
</style>
"""
