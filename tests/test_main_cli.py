"""Tests for src.main CLI parsing and --agents / --no-trading wiring.

Crew execution is mocked: no LLM, network, or broker calls.
"""

from unittest.mock import MagicMock, patch

import pytest

import src.main as main_module


def _run_with_mocks(**kwargs):
    crew = MagicMock()
    crew.kickoff.return_value = "result"
    with patch.object(main_module, "load_dotenv"), patch.object(
        main_module, "Crew", return_value=crew
    ) as crew_cls:
        main_module.run("NVDA", **kwargs)
    return crew_cls.call_args.kwargs


def test_run_default_all_agents_plus_trading(profiles):
    kwargs = _run_with_mocks()
    assert len(kwargs["agents"]) == len(profiles) + 1
    assert len(kwargs["tasks"]) == len(profiles) + 1


def test_run_agents_filter_subset(profiles):
    names = list(profiles)[:2]
    kwargs = _run_with_mocks(only_agents=names)
    assert len(kwargs["agents"]) == 3  # 2 research + trading
    assert len(kwargs["tasks"]) == 3


def test_run_no_trading_research_only(profiles):
    names = list(profiles)[:1]
    kwargs = _run_with_mocks(only_agents=names, include_trading=False)
    assert len(kwargs["agents"]) == 1
    assert len(kwargs["tasks"]) == 1


def test_run_unknown_agent_exits():
    with pytest.raises(SystemExit, match="Unknown research agent"):
        main_module.run("NVDA", only_agents=["no_such_agent"])


def test_cli_parses_agents_and_no_trading(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        main_module, "run", lambda *a, **kw: captured.update(args=a, kwargs=kw)
    )
    monkeypatch.setattr(
        "sys.argv",
        ["prog", "NVDA", "--agents", "risk_analyst, quant_technical", "--no-trading"],
    )
    main_module.main()
    assert captured["args"] == ("NVDA",)
    assert captured["kwargs"]["only_agents"] == ["risk_analyst", "quant_technical"]
    assert captured["kwargs"]["include_trading"] is False


def test_cli_no_filter_runs_all(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        main_module, "run", lambda *a, **kw: captured.update(args=a, kwargs=kw)
    )
    monkeypatch.setattr("sys.argv", ["prog"])
    main_module.main()
    assert captured["args"] == ("AAPL",)
    assert captured["kwargs"]["only_agents"] is None
    assert captured["kwargs"]["include_trading"] is True
