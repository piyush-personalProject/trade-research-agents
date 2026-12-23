"""Main entry point - orchestrates Research and Trading agents via CrewAI."""

import sys


def _force_utf8_stdio() -> None:
    """Reconfigure stdio to UTF-8 before CrewAI imports.

    On Windows, Python defaults stdout/stderr to cp1252, which cannot encode the
    emoji and other Unicode CrewAI prints during a run (event-bus status lines,
    the ephemeral trace link). Those prints raise ``UnicodeEncodeError`` and, in
    the tracing path, abort ephemeral trace sharing. Reconfiguring the streams
    to UTF-8 first makes tracing and console output work reliably.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


_force_utf8_stdio()

from dotenv import load_dotenv
from crewai import Crew, Process

from src.agents.research_agent import (
    EXECUTION_MODES,
    create_research_agents,
    load_execution_mode,
    load_research_agent_configs,
)
from src.agents.trading_agent import create_trading_agent
from src.tasks.research_task import create_research_tasks, create_trading_task
from src.trace_log import LocalTraceLog, cloud_tracing_enabled


def run(symbol: str = "AAPL", only_agents=None, include_trading: bool = True,
        execution=None):
    load_dotenv()

    agent_configs = load_research_agent_configs()
    if only_agents:
        unknown = [n for n in only_agents if n not in agent_configs]
        if unknown:
            raise SystemExit(
                f"Unknown research agent(s): {', '.join(unknown)}\n"
                f"Valid names: {', '.join(agent_configs)}"
            )
        agent_configs = {name: agent_configs[name] for name in only_agents}
    research_agents = create_research_agents(only=only_agents)

    mode = (execution or load_execution_mode()).strip().lower()
    if mode not in EXECUTION_MODES:
        raise SystemExit(
            f"Invalid execution mode {mode!r}. Valid modes: {', '.join(EXECUTION_MODES)}"
        )
    research_tasks = create_research_tasks(
        symbol, research_agents, agent_configs, parallel=(mode == "parallel")
    )
    agents = list(research_agents)
    tasks = list(research_tasks)
    if include_trading:
        trading_agent = create_trading_agent()
        researcher_names = [agent.role for agent in research_agents]
        trading_task = create_trading_task(
            symbol,
            trading_agent,
            context=research_tasks,
            researcher_names=researcher_names,
        )
        agents.append(trading_agent)
        tasks.append(trading_task)

    crew = Crew(
        agents=agents,
        tasks=tasks,
        process=Process.sequential,
        tracing=cloud_tracing_enabled(),
        verbose=True,
    )

    with LocalTraceLog(symbol) as trace_log:
        print(f"Local trace: {trace_log.path}")
        result = crew.kickoff()
    print("\n" + "=" * 70)
    print("TRADING DECISION (from Portfolio & Trading Analyst)" if include_trading else "RESEARCH RESULT")
    print("=" * 70)
    print(result)
    return result


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Run research agents (+ trading analyst) for a symbol."
    )
    parser.add_argument("symbol", nargs="?", default="AAPL")
    parser.add_argument(
        "--agents",
        default=None,
        help="Comma-separated research agent names to run "
        "(config/agents.yaml keys, e.g. risk_analyst,quant_technical). "
        "Omit to run all research agents.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--parallel", dest="execution", action="store_const", const="parallel",
        help="Run research agents in parallel (default, or config/agents.yaml).",
    )
    mode_group.add_argument(
        "--sequential", dest="execution", action="store_const", const="sequential",
        help="Run research agents one after another.",
    )
    parser.add_argument(
        "--no-trading",
        action="store_true",
        help="Run research agents only, skip the trading analyst.",
    )
    args = parser.parse_args()
    only = (
        [name.strip() for name in args.agents.split(",") if name.strip()]
        if args.agents
        else None
    )
    run(args.symbol, only_agents=only, include_trading=not args.no_trading,
        execution=args.execution)


if __name__ == "__main__":
    main()
