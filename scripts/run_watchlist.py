"""Scheduled watchlist run: python scripts/run_watchlist.py [--force] [--config PATH]

Cron (Mac/Linux, weekdays 21:00 SGT = pre-US-open):
  0 21 * * 1-5 cd ~/trade-research-agents && .venv/bin/python scripts/run_watchlist.py >> watchlist.log 2>&1
Windows Task Scheduler: daily 21:00, action:
  .venv\\Scripts\\python.exe scripts\\run_watchlist.py
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.watchlist import DEFAULT_CONFIG, load_watchlist, run_watchlist


def main() -> int:
    parser = argparse.ArgumentParser(description="Run agents for watchlist symbols.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--force", action="store_true",
                        help="Run even on US market holidays/weekends.")
    args = parser.parse_args()
    summary = run_watchlist(load_watchlist(Path(args.config)), force=args.force)
    if summary["skipped"]:
        print(f"Skipped: {summary['reason']} (use --force to run anyway)")
        return 0
    failed = 0
    for result in summary["results"]:
        if result["ok"]:
            print(f"OK   {result['symbol']}: {result['report']}")
        else:
            failed += 1
            print(f"FAIL {result['symbol']}: {result['error']}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
