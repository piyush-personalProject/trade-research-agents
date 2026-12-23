"""Tests for task factories."""

from src.contracts import ResearchBrief, TradeDecision
from src.tasks.research_task import create_research_tasks, create_trading_task


def test_create_research_tasks_one_per_agent(research_agents, profiles):
    tasks = create_research_tasks("AAPL", research_agents, profiles)
    assert len(tasks) == len(research_agents)


def test_research_task_bound_to_agent_and_contains_symbol(research_agents, profiles):
    tasks = create_research_tasks("TSLA", research_agents, profiles)
    for task, agent in zip(tasks, research_agents):
        assert task.agent == agent
        assert "TSLA" in task.description
        assert task.expected_output


def test_research_task_has_print_callback(research_agents, profiles):
    tasks = create_research_tasks("AAPL", research_agents, profiles)
    for task in tasks:
        assert callable(task.callback)


def test_trading_task_receives_all_research_tasks_as_context(
    research_agents, profiles, trading_agent
):
    research_tasks = create_research_tasks("AAPL", research_agents, profiles)
    task = create_trading_task("AAPL", trading_agent, context=research_tasks)
    assert task.context == research_tasks


def test_trading_task_description_mentions_symbol(trading_agent):
    task = create_trading_task("NVDA", trading_agent)
    assert "NVDA" in task.description
    assert task.expected_output


def test_research_tasks_use_typed_contract(research_agents, profiles):
    tasks = create_research_tasks("AAPL", research_agents, profiles)
    for task in tasks:
        assert task.output_pydantic is ResearchBrief


def test_trading_task_uses_typed_contract(trading_agent):
    task = create_trading_task("AAPL", trading_agent)
    assert task.output_pydantic is TradeDecision


def test_research_tasks_run_in_parallel(research_agents, profiles):
    from src.tasks.research_task import create_research_tasks, create_trading_task

    tasks = create_research_tasks("NVDA", research_agents, profiles)
    assert tasks and all(t.async_execution for t in tasks)


def test_research_agents_named_for_famous_managers(profiles):
    roles = " | ".join(cfg["role"] for cfg in profiles.values())
    for manager in ("Buffett", "Graham", "Dalio", "Lynch", "Swensen", "Simons"):
        assert manager in roles
    # role format: "<Manager> — <Strategy>"
    assert all("—" in cfg["role"] for cfg in profiles.values())
