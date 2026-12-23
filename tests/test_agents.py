"""Tests for agent factories and config loading."""

from src.agents.research_agent import load_research_agent_configs

READ_ONLY_TOOL_NAMES = {
    "tiger_market_data",
    "tiger_positions",
    "tiger_account_info",
    "tiger_search_symbols",
}

ORDER_TOOL_NAMES = {
    "tiger_place_order",
    "tiger_preview_order",
    "tiger_cancel_order",
    "tiger_order_status",
}


def test_load_research_agent_configs_returns_profiles():
    profiles = load_research_agent_configs()
    assert isinstance(profiles, dict)
    assert len(profiles) >= 1
    for cfg in profiles.values():
        assert cfg.get("role")
        assert cfg.get("goal")
        assert cfg.get("backstory")


def test_create_research_agents_builds_one_agent_per_profile(research_agents, profiles):
    assert len(research_agents) == len(profiles)
    roles = {agent.role for agent in research_agents}
    assert roles == {cfg["role"] for cfg in profiles.values()}


def test_research_agents_are_read_only_and_non_delegating(research_agents):
    for agent in research_agents:
        tool_names = {tool.name for tool in agent.tools}
        assert tool_names == READ_ONLY_TOOL_NAMES
        assert ORDER_TOOL_NAMES.isdisjoint(tool_names)
        assert agent.allow_delegation is False


def test_trading_agent_has_read_and_order_tools(trading_agent):
    tool_names = {tool.name for tool in trading_agent.tools}
    assert READ_ONLY_TOOL_NAMES.issubset(tool_names)
    assert ORDER_TOOL_NAMES.issubset(tool_names)
    assert len(tool_names) == 8
    assert trading_agent.allow_delegation is False
    assert trading_agent.role == "Portfolio & Trading Analyst"


def test_create_research_agents_filter_subset(profiles):
    from src.agents.research_agent import create_research_agents

    names = list(profiles)[:2]
    agents = create_research_agents(only=names)
    assert len(agents) == 2
    assert {agent.role for agent in agents} == {profiles[n]["role"] for n in names}


def test_create_research_agents_filter_unknown_raises():
    import pytest

    from src.agents.research_agent import create_research_agents

    with pytest.raises(ValueError, match="Unknown research agent"):
        create_research_agents(only=["no_such_agent"])


def test_create_research_agents_no_filter_builds_all(research_agents, profiles):
    from src.agents.research_agent import create_research_agents

    assert len(create_research_agents(only=None)) == len(profiles)
    assert len(create_research_agents(only=[])) == len(profiles)
    assert len(research_agents) == len(profiles)
