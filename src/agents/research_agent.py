"""Research Agents - config-driven: each profile's system prompt lives in config/agents.yaml."""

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
                llm=llm,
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
