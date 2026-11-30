import pytest
from mcp import Client

from dealscout import mcp_server
from dealscout.models import Assessment, BuyerScore, Company, Source, SubScores
from dealscout.store import Store

READ_ONLY = {"dealscout_list_runs", "dealscout_get_run", "dealscout_get_buyer", "dealscout_research_buyer"}
WRITES = {"dealscout_score_buyers", "dealscout_review_buyer"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


def assessment(fit):
    return Assessment(
        sub_scores=SubScores(strategic_fit=fit, financial_capacity=20, acquisition_appetite=15, timing_signals=10),
        reasons=["Buys fleet software"], risks=["Integration cost"], evidence=["Acquired 3 firms (Reuters, 2026-05-01)"], confidence="high",
    )


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "mcp.db"
    monkeypatch.setenv("DEALSCOUT_DB", str(path))
    Store(path).save_run(
        Company(name="RouteWise", industry="Fleet SaaS", description="Fleet software"),
        [
            BuyerScore(buyer="Trimline", total=80, tier="pursue", provider="fake", assessment=assessment(35),
                       sources=[Source(title="Wikipedia: Trimline", url="https://en.wikipedia.org/wiki/Trimline")]),
            BuyerScore(buyer="Gulf Mobility", total=50, tier="maybe", provider="fake", assessment=assessment(5)),
        ],
    )
    return path


def text(result):
    return "\n".join(block.text for block in result.content if getattr(block, "text", None))


@pytest.mark.anyio
async def test_tools_are_listed_with_safety_annotations():
    async with Client(mcp_server.mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert READ_ONLY | WRITES <= set(tools)
    for name in READ_ONLY:
        assert tools[name].annotations.read_only_hint is True, name
    for name in WRITES:
        assert tools[name].annotations.read_only_hint is False, name
        assert tools[name].annotations.destructive_hint is False, name
    assert "explicitly" in tools["dealscout_review_buyer"].description  # the model must not decide on its own


@pytest.mark.anyio
async def test_get_run_shows_ranking_shortlist_and_queue(db):
    async with Client(mcp_server.mcp) as client:
        runs = text(await client.call_tool("dealscout_list_runs", {}))
        run = text(await client.call_tool("dealscout_get_run", {}))  # defaults to the latest run
    assert "Run 1" in runs and "RouteWise" in runs and "2 waiting" in runs
    assert "| 1 | Trimline | 80 | pursue | waiting for review |" in run
    assert "Waiting for review: Trimline, Gulf Mobility" in run


@pytest.mark.anyio
async def test_get_buyer_shows_scores_evidence_and_sources(db):
    async with Client(mcp_server.mcp) as client:
        buyer = text(await client.call_tool("dealscout_get_buyer", {"run_id": 1, "buyer": "Trimline"}))
    assert "Strategic fit 35/40" in buyer
    assert "Acquired 3 firms (Reuters, 2026-05-01)" in buyer
    assert "[Wikipedia: Trimline](https://en.wikipedia.org/wiki/Trimline)" in buyer


@pytest.mark.anyio
async def test_review_follows_the_same_rules_as_the_screen(db):
    async with Client(mcp_server.mcp) as client:
        ok = await client.call_tool("dealscout_review_buyer", {"run_id": 1, "buyer": "Trimline", "action": "approve"})
        no_note = await client.call_tool("dealscout_review_buyer", {"run_id": 1, "buyer": "Gulf Mobility", "action": "edit", "score": 75})
    assert not ok.is_error and "Trimline: approved" in text(ok)
    assert no_note.is_error and "needs a note" in text(no_note)
    assert Store(db).results(1)[0].status == "approved"


@pytest.mark.anyio
async def test_errors_tell_the_model_what_to_do_next(db):
    async with Client(mcp_server.mcp) as client:
        missing_run = await client.call_tool("dealscout_get_run", {"run_id": 99})
        missing_buyer = await client.call_tool("dealscout_get_buyer", {"run_id": 1, "buyer": "Nobody"})
    assert missing_run.is_error and "dealscout_list_runs" in text(missing_run)
    assert missing_buyer.is_error and "Trimline" in text(missing_buyer)  # lists the buyers that do exist


@pytest.mark.anyio
async def test_score_buyers_creates_a_run(db, monkeypatch):
    class FakeLLM:
        name = "fake"

        def assess(self, system, prompt):
            return assessment(38 if "Buyer: Aramex\n" in prompt else 2)

    monkeypatch.setattr(mcp_server, "make_llm", lambda: FakeLLM())
    args = {
        "company": {"name": "Atlas Couriers", "industry": "Logistics", "description": "Courier network in Libya"},
        "buyers": [{"name": "Aramex", "notes": "Buys couriers"}, {"name": "OrbitPay"}],
        "research": False,
    }
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool("dealscout_score_buyers", args)
    assert not result.is_error
    assert "Run 2" in text(result) and "| 1 | Aramex |" in text(result)
    assert Store(db).latest_run_id() == 2


@pytest.mark.anyio
async def test_report_resource_and_review_prompt(db):
    async with Client(mcp_server.mcp) as client:
        report = await client.read_resource("dealscout://runs/1/report")
        prompt = await client.get_prompt("dealscout_review_session", {"run_id": "1"})
    assert "# DealScout report: RouteWise (run 1)" in report.contents[0].text
    assert "one buyer at a time" in prompt.messages[0].content.text
