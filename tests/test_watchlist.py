"""Watchlist runner tests: mocked crew runner, no LLM/broker calls."""

from datetime import date

import pytest

from src.watchlist import is_us_trading_day, load_watchlist, run_watchlist

TRADING_DAY = date(2026, 12, 23)  # Wednesday
CHRISTMAS = date(2026, 12, 25)    # Friday holiday
SATURDAY = date(2026, 12, 26)


def test_trading_day_calendar():
    assert is_us_trading_day(TRADING_DAY)
    assert not is_us_trading_day(CHRISTMAS)
    assert not is_us_trading_day(SATURDAY)


def test_load_watchlist_defaults(tmp_path):
    cfg = tmp_path / "watchlist.yaml"
    cfg.write_text("watchlist:\n  - symbol: nvda\n  - symbol: AAPL\n    agents: [risk_analyst]\n    trading: true\n")
    entries = load_watchlist(cfg)
    assert entries[0] == {"symbol": "NVDA", "agents": None, "trading": False, "execution": None}
    assert entries[1]["agents"] == ["risk_analyst"]
    assert entries[1]["trading"] is True


def test_load_watchlist_rejects_bad_entries(tmp_path):
    cfg = tmp_path / "watchlist.yaml"
    cfg.write_text("watchlist:\n  - agents: [risk_analyst]\n")
    with pytest.raises(ValueError, match="missing symbol"):
        load_watchlist(cfg)


def test_run_watchlist_writes_reports(tmp_path):
    calls = []

    def fake_runner(symbol, only_agents=None, include_trading=False, execution=None):
        calls.append((symbol, only_agents, include_trading))
        return f"brief for {symbol}"

    entries = [
        {"symbol": "NVDA", "agents": None, "trading": False},
        {"symbol": "AAPL", "agents": ["risk_analyst"], "trading": True},
    ]
    summary = run_watchlist(entries, runner=fake_runner,
                            reports_dir=tmp_path, today=TRADING_DAY)
    assert not summary["skipped"]
    assert all(r["ok"] for r in summary["results"])
    assert calls == [("NVDA", None, False), ("AAPL", ["risk_analyst"], True)]
    reports = list(tmp_path.glob("2026-12-23-*-NVDA.md"))
    assert len(reports) == 1  # timestamped: YYYY-MM-DD-HHMM-SYMBOL.md
    report = reports[0].read_text()
    assert "brief for NVDA" in report
    assert "research-only" in report


def test_run_watchlist_skips_holiday_unless_forced(tmp_path):
    entries = [{"symbol": "NVDA", "agents": None, "trading": False}]
    summary = run_watchlist(entries, runner=lambda *a, **k: "x",
                            reports_dir=tmp_path, today=CHRISTMAS)
    assert summary["skipped"]
    forced = run_watchlist(entries, runner=lambda *a, **k: "x",
                           reports_dir=tmp_path, today=CHRISTMAS, force=True)
    assert not forced["skipped"] and forced["results"][0]["ok"]


def test_run_watchlist_one_failure_does_not_stop_rest(tmp_path):
    def flaky(symbol, only_agents=None, include_trading=False, execution=None):
        if symbol == "BAD":
            raise RuntimeError("boom")
        return "ok"

    entries = [{"symbol": s, "agents": None, "trading": False}
               for s in ("BAD", "NVDA")]
    summary = run_watchlist(entries, runner=flaky,
                            reports_dir=tmp_path, today=TRADING_DAY)
    assert [r["ok"] for r in summary["results"]] == [False, True]
