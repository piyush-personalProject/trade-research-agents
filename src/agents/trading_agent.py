"""Trading Agent - portfolio analysis and trade recommendations via Tiger Broker."""

from crewai import Agent

from src.agents.research_agent import resolve_model

from src.tools.tiger_mcp_tools import get_tiger_tools
from src.tools.tiger_trade_tools import get_tiger_trade_tools


def create_trading_agent(llm=None) -> Agent:
    return Agent(
        role="Portfolio & Trading Analyst",
        goal=(
            "Analyze the portfolio and current market state through Tiger Broker and "
            "produce a concrete trade recommendation (buy / sell / hold) grounded in "
            "the research brief, then execute it as an order when warranted, while "
            "respecting risk limits and account constraints."
        ),
        backstory=(
            "You are a disciplined trading analyst connected to Tiger Broker's "
            "live market data and account feeds. You surface real-time quotes, "
            "positions, and account balances to validate the research, and you "
            "execute trades through Tiger's OpenAPI order tools. You preview orders "
            "before submitting them and only trade within the account's risk limits."
        ),
        tools=get_tiger_tools() + get_tiger_trade_tools(),
        llm=llm if llm is not None else resolve_model("trading"),
        verbose=True,
        allow_delegation=False,
    )
