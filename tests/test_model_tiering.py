"""Per-agent model tiering: config tiers, per-agent override, env override."""

from src.agents.research_agent import (
    create_research_agents,
    load_model_tiers,
    load_research_agent_configs,
    resolve_model,
)
from src.agents.trading_agent import create_trading_agent


def _model_name(agent):
    llm = agent.llm
    return getattr(llm, "model", llm)


def test_config_tiers():
    tiers = load_model_tiers()
    assert tiers["research"] == "gpt-4o-mini"
    assert tiers["trading"] == "gpt-4o"


def test_researchers_cheap_except_strong_overrides():
    profiles = load_research_agent_configs()
    agents = create_research_agents()
    by_role = {a.role: _model_name(a) for a in agents}
    for name, cfg in profiles.items():
        expected = cfg.get("model") or "gpt-4o-mini"
        assert expected in str(by_role[cfg["role"]]), (name, by_role[cfg["role"]])
    assert profiles["dcf_valuator"]["model"] == "gpt-4o"
    assert profiles["risk_analyst"]["model"] == "gpt-4o"


def test_trading_agent_strong_tier():
    assert "gpt-4o" in str(_model_name(create_trading_agent()))
    assert "mini" not in str(_model_name(create_trading_agent()))


def test_env_override(monkeypatch):
    monkeypatch.setenv("RESEARCH_MODEL", "custom-cheap")
    monkeypatch.setenv("TRADING_MODEL", "custom-strong")
    assert resolve_model("research", {}) == "custom-cheap"
    assert resolve_model("trading", {}) == "custom-strong"
    # per-agent YAML beats env
    assert resolve_model("research", {"model": "agent-model"}) == "agent-model"


def test_explicit_llm_wins():
    agents = create_research_agents(llm="explicit-model", only=["equity_screener"])
    assert "explicit-model" in str(_model_name(agents[0]))
