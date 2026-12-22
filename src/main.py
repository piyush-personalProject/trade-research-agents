"""Main entry point - orchestrates Research and Trading agents via CrewAI."""

from dotenv import load_dotenv
from crewai import Crew, Process

from src.agents.research_agent import (
    create_research_agents,
    load_research_agent_configs,
)
from src.agents.trading_agent import create_trading_agent
from src.tasks.research_task import create_research_tasks, create_trading_task


def run(symbol: str = "AAPL"):
    load_dotenv()

    agent_configs = load_research_agent_configs()
    research_agents = create_research_agents()
    trading_agent = create_trading_agent()

    research_tasks = create_research_tasks(symbol, research_agents, agent_configs)
    researcher_names = [agent.role for agent in research_agents]
    trading_task = create_trading_task(
        symbol,
        trading_agent,
        context=research_tasks,
        researcher_names=researcher_names,
    )

    crew = Crew(
        agents=research_agents + [trading_agent],
        tasks=research_tasks + [trading_task],
        process=Process.sequential,
        tracing=True,
        verbose=True,
    )

    result = crew.kickoff()
    print("\n" + "=" * 70)
    print("TRADING DECISION (from Portfolio & Trading Analyst)")
    print("=" * 70)
    print(result)


def main():
    import sys

    symbol = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
    run(symbol)


if __name__ == "__main__":
    main()
