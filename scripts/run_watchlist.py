"""Scheduled watchlist run.

One-shot (scheduler-driven):
  python scripts/run_watchlist.py [--force] [--config PATH]
Loop mode (process stays alive, e.g. every 4 hours):
  python scripts/run_watchlist.py --interval-hours 4
  python scripts/run_watchlist.py --interval-hours 4 --max-runs 6

Cron every 4 hours (Mac/Linux):
  0 */4 * * 1-5 cd ~/trade-research-agents && .venv/bin/python scripts/run_watchlist.py >> watchlist.log 2>&1
Windows Task Scheduler: daily trigger, repeat every 4 hours, action:
  .venv\\Scripts\\python.exe scripts\\run_watchlist.py
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.watchlist import DEFAULT_CONFIG, load_watchlist, run_watchlist


def main() -> int:
    parser = argparse.ArgumentParser(description="Run agents for watchlist symbols.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--force", action="store_true",
                        help="Run even on US market holidays/weekends.")
    parser.add_argument("--interval-hours", type=float, default=None,
                        help="Loop mode: repeat every N hours (e.g. 4). "
                             "Ctrl+C to stop. Omit for one-shot.")
    parser.add_argument("--max-runs", type=int, default=None,
                        help="Loop mode only: stop after N runs.")
    args = parser.parse_args()
    if args.interval_hours is not None and args.interval_hours <= 0:
        parser.error("--interval-hours must be positive")
    return run_loop(args)


def run_once(args) -> int:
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


def run_loop(args, sleep=time.sleep) -> int:
    """One-shot when no interval; otherwise repeat every interval-hours."""
    if args.interval_hours is None:
        return run_once(args)
    runs = 0
    last_code = 0
    try:
        while True:
            runs += 1
            print(f"--- watchlist run {runs} ---", flush=True)
            last_code = run_once(args)
            if args.max_runs is not None and runs >= args.max_runs:
                return last_code
            print(f"Sleeping {args.interval_hours}h until next run "
                  f"(Ctrl+C to stop)", flush=True)
            sleep(args.interval_hours * 3600)
    except KeyboardInterrupt:
        print("Stopped.")
        return last_code


if __name__ == "__main__":
    raise SystemExit(main())
