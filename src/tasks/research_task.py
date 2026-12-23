"""Research and Trading tasks for CrewAI orchestration."""

import json
import re
from typing import Any, Dict, List, Optional, Tuple, Type

from pydantic import BaseModel, ValidationError

from crewai import Task

from src.safe_print import safe_print

from src.contracts import ResearchBrief, TradeDecision

DEFAULT_RESEARCH_DESCRIPTION = (
    "Conduct thorough research on {symbol} from the perspective of your role "
    "({role}). Fetch relevant market data, news, sentiment, and fundamentals. "
    "Produce a concise research brief with a clear bullish/bearish/neutral stance "
    "and supporting rationale, staying within your specialty."
)

STRICT_JSON_INSTRUCTION = (
    " Respond with ONE valid JSON object only (no markdown, no commentary): "
    "every key double-quoted, every string double-quoted, no trailing commas, "
    "no unquoted values. Example shape: "
    '{"symbol": "NVDA", "stance": "bullish", "confidence": 0.7}.'
)


def repair_json_text(text: str) -> str:
    """Repair common LLM JSON slips: unquoted keys, single quotes, trailing commas."""
    repaired = re.sub(r"([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:", r'\1"\2":', text)
    repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
    return repaired


def make_output_guardrail(model: Type[BaseModel]):
    """CrewAI guardrail: validate/repair structured output, retry on failure.

    Returns (True, output) when output parses into ``model`` (after repair),
    else (False, feedback) so CrewAI retries the task with that feedback
    (guardrail_max_retries) instead of crashing the whole crew on one
    malformed JSON brief.
    """

    def guardrail(output) -> Tuple[bool, Any]:
        parsed = getattr(output, "pydantic", None)
        if isinstance(parsed, model):
            return True, output
        raw = getattr(output, "raw", None) or str(output)
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        candidate = match.group() if match else raw
        for text in (candidate, repair_json_text(candidate)):
            try:
                validated = model.model_validate_json(text)
            except ValidationError:
                continue
            output.pydantic = validated
            return True, output
        return False, (
            f"Output was not valid JSON for {model.__name__}. "
            "Reply with ONE valid JSON object only: every key and string "
            "double-quoted, no trailing commas, no markdown fences."
        )

    return guardrail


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
        safe_print("\n" + "=" * 70)
        safe_print(f"RESEARCH BRIEF  -  {role}")
        safe_print("=" * 70)
        safe_print(body)
        return output

    return callback


def create_research_tasks(
    symbol: str,
    agents: List,
    agent_configs: Optional[Dict] = None,
    parallel: bool = True,
) -> List[Task]:
    """Create one research task per research agent.

    Task instructions are read from each agent's ``task_description`` /
    ``expected_output`` in ``agent_configs`` (config/agents.yaml). Agents without a
    custom template fall back to the generic research brief. Each task prints its
    brief via a callback as soon as it finishes (before the trading task runs).
    Research tasks run in parallel by default (async_execution=parallel);
    parallel=False runs them sequentially. The trading task,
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
                expected_output=expected_output.format(symbol=symbol, role=agent.role)
                + STRICT_JSON_INSTRUCTION,
                agent=agent,
                output_pydantic=ResearchBrief,
                guardrail=make_output_guardrail(ResearchBrief),
                guardrail_max_retries=3,
                callback=_print_brief_callback(agent.role),
                async_execution=parallel,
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
        guardrail=make_output_guardrail(TradeDecision),
        guardrail_max_retries=3,
        context=context or [],
    )
