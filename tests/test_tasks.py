"""Tests for task factories."""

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
