"""Shared fixtures for the test suite."""

import pytest

from src.agents.research_agent import create_research_agents, load_research_agent_configs
from src.agents.trading_agent import create_trading_agent


@pytest.fixture(scope="session")
def profiles():
    return load_research_agent_configs()


@pytest.fixture(scope="session")
def research_agents():
    return create_research_agents()


@pytest.fixture(scope="session")
def trading_agent():
    return create_trading_agent()
