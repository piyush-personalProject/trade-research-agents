"""Structured-output guardrail: repair/retry instead of crew crash."""

from types import SimpleNamespace

from src.contracts import ResearchBrief
from src.tasks.research_task import make_output_guardrail, repair_json_text

# Exact failure shape from Mac run: unquoted keys
BAD_JSON = '{\n  symbol: "NVDA",\n  analyst: "Warren Buffett",\n  stance: "bullish",\n  thesis: "Moat",\n  rationale: "Strong",\n  price_target: "$160"\n}'


def test_repair_unquoted_keys():
    repaired = repair_json_text(BAD_JSON)
    brief = ResearchBrief.model_validate_json(repaired)
    assert brief.symbol == "NVDA"
    assert brief.price_target == "$160"


def test_guardrail_repairs_malformed_brief():
    guardrail = make_output_guardrail(ResearchBrief)
    output = SimpleNamespace(raw=BAD_JSON, pydantic=None)
    ok, result = guardrail(output)
    assert ok
    assert result.pydantic.symbol == "NVDA"


def test_guardrail_rejects_unrepairable_with_feedback():
    guardrail = make_output_guardrail(ResearchBrief)
    output = SimpleNamespace(raw="not json at all", pydantic=None)
    ok, feedback = guardrail(output)
    assert not ok
    assert "valid JSON" in feedback


def test_guardrail_passes_valid_pydantic():
    guardrail = make_output_guardrail(ResearchBrief)
    brief = ResearchBrief(symbol="AAPL", analyst="x", stance="neutral",
                          thesis="t", rationale="r")
    output = SimpleNamespace(raw=brief.model_dump_json(), pydantic=brief)
    ok, _ = guardrail(output)
    assert ok


def test_tasks_have_guardrail_and_retries(research_agents, profiles, trading_agent):
    from src.tasks.research_task import create_research_tasks, create_trading_task

    tasks = create_research_tasks("NVDA", research_agents, profiles)
    assert all(t.guardrail is not None for t in tasks)
    assert all(t.guardrail_max_retries == 3 for t in tasks)
    assert all("valid JSON" in t.expected_output for t in tasks)
    trading = create_trading_task("NVDA", trading_agent, context=tasks)
    assert trading.guardrail is not None
