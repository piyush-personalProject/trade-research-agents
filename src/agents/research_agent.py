"""Research Agents - config-driven: each profile's system prompt lives in config/agents.yaml."""

import os
from pathlib import Path
from typing import List

import yaml
from crewai import Agent

from src.tools.tiger_mcp_tools import get_tiger_tools

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "agents.yaml"


def load_research_agent_configs() -> dict:
    """Return the research-agent profiles defined in config/agents.yaml."""
    with CONFIG_PATH.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    profiles = data.get("research_agents")
    if profiles is None:
        single = data.get("research_agent")
        profiles = {"research_agent": single} if single else {}
    return profiles


EXECUTION_MODES = ("parallel", "sequential")
DEFAULT_EXECUTION = "parallel"


def load_execution_mode(path=None) -> str:
    """Execution mode from config/agents.yaml top-level `execution:`.

    Defaults to parallel when absent; invalid values raise ValueError.
    """
    with (path or CONFIG_PATH).open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    mode = str(data.get("execution") or DEFAULT_EXECUTION).strip().lower()
    if mode not in EXECUTION_MODES:
        raise ValueError(
            f"Invalid execution mode {mode!r} in config. "
            f"Valid modes: {', '.join(EXECUTION_MODES)}"
        )
    return mode


def load_model_tiers(path=None) -> dict:
    """Model tiers from config/agents.yaml top-level `models:` block."""
    with (path or CONFIG_PATH).open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    models = data.get("models") or {}
    return {
        "research": models.get("research"),
        "trading": models.get("trading"),
    }


def resolve_model(tier: str, agent_cfg: dict = None, path=None):
    """Model for a tier/agent. Precedence: per-agent YAML `model:` >
    env RESEARCH_MODEL/TRADING_MODEL > config `models:` tier > None
    (CrewAI default)."""
    if agent_cfg and agent_cfg.get("model"):
        return str(agent_cfg["model"])
    env = os.getenv(f"{tier.upper()}_MODEL", "").strip()
    if env:
        return env
    return load_model_tiers(path).get(tier)


def create_research_agents(llm=None, only=None) -> List[Agent]:
    """Build CrewAI Agents for research profiles in config.

    only: optional iterable of profile names (config/agents.yaml keys).
    None/empty builds all profiles. Unknown names raise ValueError.
    """
    profiles = load_research_agent_configs()
    if only:
        unknown = [n for n in only if n not in profiles]
        if unknown:
            raise ValueError(
                f"Unknown research agent(s): {', '.join(unknown)}. "
                f"Valid names: {', '.join(profiles)}"
            )
        profiles = {name: profiles[name] for name in only}
    tools = get_tiger_tools()
    agents = []
    for name, cfg in profiles.items():
        agents.append(
            Agent(
                role=cfg.get("role", name),
                goal=cfg.get("goal", ""),
                backstory=cfg.get("backstory", ""),
                tools=tools,
                llm=llm if llm is not None else resolve_model("research", cfg),
                verbose=cfg.get("verbose", True),
                allow_delegation=cfg.get("allow_delegation", False),
            )
        )
    return agents


def create_research_agent(llm=None) -> Agent:
    """Convenience wrapper: first configured profile, or a generic default."""
    agents = create_research_agents(llm)
    if agents:
        return agents[0]
    return Agent(
        role="Financial Research Analyst",
        goal="Gather and synthesize market research to support trading decisions.",
        backstory="You are an experienced financial research analyst.",
        tools=get_tiger_tools(),
        llm=llm,
        verbose=True,
        allow_delegation=False,
    )
