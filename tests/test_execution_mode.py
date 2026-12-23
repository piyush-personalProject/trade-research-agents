"""Execution mode: parallel default, config, CLI and watchlist overrides."""

from unittest.mock import MagicMock, patch

import pytest

import src.main as main_module
from src.agents.research_agent import load_execution_mode
from src.tasks.research_task import create_research_tasks
from src.watchlist import load_watchlist, run_watchlist
from datetime import date


def test_config_default_parallel():
    assert load_execution_mode() == "parallel"


def test_config_sequential_and_invalid(tmp_path):
    cfg = tmp_path / "agents.yaml"
    cfg.write_text("execution: sequential\nresearch_agents: {}\n")
    assert load_execution_mode(cfg) == "sequential"
    cfg.write_text("research_agents: {}\n")
    assert load_execution_mode(cfg) == "parallel"
    cfg.write_text("execution: sideways\n")
    with pytest.raises(ValueError, match="Invalid execution"):
        load_execution_mode(cfg)


def test_tasks_parallel_flag(research_agents, profiles):
    parallel = create_research_tasks("NVDA", research_agents, profiles, parallel=True)
    sequential = create_research_tasks("NVDA", research_agents, profiles, parallel=False)
    assert all(t.async_execution for t in parallel)
    assert not any(t.async_execution for t in sequential)


def _run_kwargs(**kwargs):
    crew = MagicMock()
    crew.kickoff.return_value = "r"
    with patch.object(main_module, "load_dotenv"), patch.object(
        main_module, "Crew", return_value=crew
    ) as crew_cls:
        main_module.run("NVDA", **kwargs)
    return crew_cls.call_args.kwargs


def test_run_sequential_override():
    kwargs = _run_kwargs(execution="sequential", include_trading=False)
    assert not any(t.async_execution for t in kwargs["tasks"])


def test_run_default_parallel():
    kwargs = _run_kwargs(include_trading=False)
    assert all(t.async_execution for t in kwargs["tasks"])


def test_run_invalid_execution_exits():
    with pytest.raises(SystemExit, match="Invalid execution"):
        main_module.run("NVDA", execution="sideways")


def test_cli_sequential_flag(monkeypatch):
    captured = {}
    monkeypatch.setattr(main_module, "run",
                        lambda *a, **kw: captured.update(kwargs=kw))
    monkeypatch.setattr("sys.argv", ["prog", "NVDA", "--sequential"])
    main_module.main()
    assert captured["kwargs"]["execution"] == "sequential"
    monkeypatch.setattr("sys.argv", ["prog", "NVDA"])
    main_module.main()
    assert captured["kwargs"]["execution"] is None  # config/default decides


def test_watchlist_execution_override(tmp_path):
    cfg = tmp_path / "watchlist.yaml"
    cfg.write_text("watchlist:\n  - symbol: NVDA\n    execution: sequential\n")
    entries = load_watchlist(cfg)
    assert entries[0]["execution"] == "sequential"
    calls = []
    run_watchlist(entries,
                  runner=lambda s, **kw: calls.append(kw) or "ok",
                  reports_dir=tmp_path, today=date(2026, 12, 23))
    assert calls[0]["execution"] == "sequential"
    cfg.write_text("watchlist:\n  - symbol: NVDA\n    execution: sideways\n")
    with pytest.raises(ValueError, match="Invalid execution"):
        load_watchlist(cfg)
