"""Research and Trading tasks for CrewAI orchestration."""

import json
from typing import Dict, List, Optional

from crewai import Task

from src.contracts import ResearchBrief, TradeDecision

DEFAULT_RESEARCH_DESCRIPTION = (
    "Conduct thorough research on {symbol} from the perspective of your role "
    "({role}). Fetch relevant market data, news, sentiment, and fundamentals. "
    "Produce a concise research brief with a clear bullish/bearish/neutral stance "
    "and supporting rationale, staying within your specialty."
)

DEFAULT_RESEARCH_OUTPUT = (
    "A research brief for the symbol including your specialty's analysis, a "
    "directional bias (bullish/bearish/neutral), and supporting rationale."
)


def _find_config(agent, agent_configs: Dict) -> Optional[dict]:
    """Return the YAML config entry matching an agent, by role."""
    for cfg in agent_configs.values():
        if cfg.get("role") == agent.role:
            return cfg
    return None


def _print_brief_callback(role: str):
    """Return a task callback that prints each researcher's brief as it completes."""

    def callback(output):
        model = getattr(output, "pydantic", None)
        body = (
            json.dumps(model.model_dump(), indent=2, ensure_ascii=True, default=str)
            if model is not None
            else getattr(output, "raw", None)
            or getattr(output, "summary", None)
            or str(output)
        )
        print("\n" + "=" * 70)
        print(f"RESEARCH BRIEF  -  {role}")
        print("=" * 70)
        print(body)
        return output

    return callback


def create_research_tasks(
    symbol: str,
    agents: List,
    agent_configs: Optional[Dict] = None,
) -> List[Task]:
    """Create one research task per research agent.

    Task instructions are read from each agent's ``task_description`` /
    ``expected_output`` in ``agent_configs`` (config/agents.yaml). Agents without a
    custom template fall back to the generic research brief. Each task prints its
    brief via a callback as soon as it finishes (before the trading task runs).
    Research tasks run in parallel (async_execution=True); the trading task,
    which depends on all briefs via context, runs after they complete.
    """
    agent_configs = agent_configs or {}
    tasks = []
    for agent in agents:
        cfg = _find_config(agent, agent_configs) or {}
        description = cfg.get("task_description") or DEFAULT_RESEARCH_DESCRIPTION
        expected_output = cfg.get("expected_output") or DEFAULT_RESEARCH_OUTPUT
        tasks.append(
            Task(
                description=description.format(symbol=symbol, role=agent.role),
                expected_output=expected_output.format(symbol=symbol, role=agent.role),
                agent=agent,
                output_pydantic=ResearchBrief,
                callback=_print_brief_callback(agent.role),
                async_execution=True,
            )
        )
    return tasks


def create_trading_task(
    symbol: str,
    agent,
    context: Optional[List[Task]] = None,
    researcher_names: Optional[List[str]] = None,
) -> Task:
    names = ", ".join(researcher_names) if researcher_names else "the research analysts"
    return Task(
        description=(
            f"Based on the research for {symbol}, review the briefs produced by "
            f"{names}. Choose the researcher whose analysis is most relevant and "
            f"well-supported for a near-term trade, then validate that thesis using "
            f"live Tiger Broker data (quote, positions, account balance) and produce "
            f"a concrete trade recommendation. Respect account limits and risk "
            f"controls. Hard limits: max order notional is $10,000, every order "
            f"requires a stop loss, and leveraged ETFs are not allowed. "
            f"If the recommendation is buy or sell, preview the order with "
            f"tiger_preview_order, then submit it with tiger_place_order; otherwise "
            f"hold and do not trade. Explicitly state the REASON you placed (or did "
            f"not place) the order: which researcher's brief you relied on, the "
            f"supporting live price/position/account evidence, and the risk logic "
            f"behind the decision."
        ),
        expected_output=(
            "A trade decision summary with these explicit sections: (1) which "
            "researcher's brief you relied on and why; (2) a clear buy / sell / hold "
            "recommendation with supporting live price, position, and account "
            "context; (3) the REASON the order was placed or not placed, including "
            "the order id, quantity, side, and price if submitted, or the specific "
            "reason for holding; and (4) a risk assessment."
        ),
        agent=agent,
        output_pydantic=TradeDecision,
        context=context or [],
    )
