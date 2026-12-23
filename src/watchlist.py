"""Watchlist runner: run the crew per symbol, write dated reports.

Designed for scheduled/frequent runs (cron / Task Scheduler):
- Research-only by default per entry (trading analyst opt-in per symbol).
- Skips US market holidays/weekends unless --force.
- One symbol failing does not stop the rest; summary + exit code report it.
- Reports land in reports/YYYY-MM-DD-HHMM-<SYMBOL>.md (ET, git-ignored),
  so repeated intraday runs do not overwrite each other.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable, Iterable, List, Optional
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "watchlist.yaml"
DEFAULT_REPORTS = ROOT / "reports"
ET = ZoneInfo("America/New_York")

# NYSE full-day holidays (observed). Extend yearly; unknown future dates
# fall back to weekday check only.
NYSE_HOLIDAYS = {
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
    date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6),
    date(2027, 11, 25), date(2027, 12, 24),
}


def is_us_trading_day(day: date) -> bool:
    """True on NYSE trading days (Mon-Fri, not a full-day holiday)."""
    return day.weekday() < 5 and day not in NYSE_HOLIDAYS


def load_watchlist(path: Path = DEFAULT_CONFIG) -> List[dict]:
    """Load and validate watchlist entries from YAML."""
    with Path(path).open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    entries = data.get("watchlist")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"No watchlist entries in {path}")
    cleaned = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("symbol"):
            raise ValueError(f"Watchlist entry missing symbol: {entry!r}")
        agents = entry.get("agents")
        if agents is not None and not (
            isinstance(agents, list) and all(isinstance(a, str) for a in agents)
        ):
            raise ValueError(f"agents must be a list of names: {entry!r}")
        execution = entry.get("execution")
        if execution is not None:
            execution = str(execution).strip().lower()
            if execution not in ("parallel", "sequential"):
                raise ValueError(
                    f"Invalid execution {execution!r} for {entry['symbol']}. "
                    "Valid modes: parallel, sequential"
                )
        cleaned.append(
            {
                "symbol": str(entry["symbol"]).upper(),
                "agents": agents or None,
                "trading": bool(entry.get("trading", False)),
                "execution": execution,
            }
        )
    return cleaned


def run_watchlist(
    entries: Iterable[dict],
    runner: Optional[Callable] = None,
    reports_dir: Path = DEFAULT_REPORTS,
    today: Optional[date] = None,
    force: bool = False,
) -> dict:
    """Run each entry, write reports, return summary dict.

    runner(symbol, only_agents=..., include_trading=...) -> result text.
    Defaults to src.main.run. Skips non-trading days unless force=True.
    """
    today = today or datetime.now(ET).date()
    if not force and not is_us_trading_day(today):
        return {"skipped": True, "reason": f"{today} is not a US trading day",
                "results": []}
    if runner is None:
        from src.main import run as runner  # local import: heavy deps
    reports_dir = Path(reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for entry in entries:
        symbol = entry["symbol"]
        started = datetime.now(ET).isoformat(timespec="seconds")
        try:
            output = runner(
                symbol,
                only_agents=entry.get("agents"),
                include_trading=bool(entry.get("trading", False)),
                execution=entry.get("execution"),
            )
            stamp = datetime.now(ET).strftime("%H%M")
            report = reports_dir / f"{today.isoformat()}-{stamp}-{symbol}.md"
            report.write_text(
                f"# {symbol} — {today.isoformat()}\n\n"
                f"- Run at (ET): {started}\n"
                f"- Agents: {', '.join(entry['agents']) if entry.get('agents') else 'all'}\n"
                f"- Trading analyst: {'yes' if entry.get('trading') else 'no (research-only)'}\n\n"
                f"{output}\n",
                encoding="utf-8",
            )
            results.append({"symbol": symbol, "ok": True, "report": str(report)})
        except Exception as exc:  # one symbol must not stop the rest
            results.append({"symbol": symbol, "ok": False, "error": str(exc)})
    return {"skipped": False, "date": today.isoformat(), "results": results}
