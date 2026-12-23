"""Loop-mode CLI tests: run_once and sleep mocked, no LLM/broker calls."""

import argparse
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "run_watchlist_cli",
    Path(__file__).resolve().parent.parent / "scripts" / "run_watchlist.py",
)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def _args(**kw):
    base = {"config": "x", "force": False, "interval_hours": None, "max_runs": None}
    base.update(kw)
    return argparse.Namespace(**base)


def test_no_interval_runs_once(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run_once", lambda args: calls.append(1) or 0)
    assert cli.run_loop(_args(), sleep=lambda s: None) == 0
    assert len(calls) == 1


def test_interval_loop_repeats_and_sleeps(monkeypatch):
    calls, sleeps = [], []
    monkeypatch.setattr(cli, "run_once", lambda args: calls.append(1) or 0)
    code = cli.run_loop(_args(interval_hours=4, max_runs=3),
                        sleep=lambda s: sleeps.append(s))
    assert code == 0
    assert len(calls) == 3
    assert sleeps == [4 * 3600, 4 * 3600]  # no sleep after final run


def test_interval_loop_returns_last_failure_code(monkeypatch):
    monkeypatch.setattr(cli, "run_once", lambda args: 1)
    assert cli.run_loop(_args(interval_hours=4, max_runs=2),
                        sleep=lambda s: None) == 1
