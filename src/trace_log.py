"""Local trace logging: JSONL per run, no CrewAI cloud account needed.

Subscribes to CrewAI's event bus (task / LLM / tool events) and appends
one JSON object per event to traces/YYYY-MM-DD-HHMMSS-<symbol>.jsonl
(git-ignored). Cloud ephemeral tracing is off by default; opt in with
CREWAI_CLOUD_TRACING=true.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRACES = ROOT / "traces"
ET = ZoneInfo("America/New_York")

_EVENT_TYPES = (
    "TaskStartedEvent", "TaskCompletedEvent", "TaskFailedEvent",
    "LLMCallStartedEvent", "LLMCallCompletedEvent", "LLMCallFailedEvent",
    "ToolUsageStartedEvent", "ToolUsageFinishedEvent", "ToolUsageErrorEvent",
)


def cloud_tracing_enabled() -> bool:
    """CrewAI cloud ephemeral tracing only when explicitly opted in."""
    return os.getenv("CREWAI_CLOUD_TRACING", "").strip().lower() in (
        "1", "true", "yes",
    )


def _event_record(event) -> dict:
    record = {
        "ts": datetime.now(ET).isoformat(timespec="milliseconds"),
        "event": type(event).__name__,
    }
    for field in ("agent_role", "task_name", "tool_name", "model",
                  "call_type", "error", "usage", "token_usage"):
        value = getattr(event, field, None)
        if value is not None:
            record[field] = value if isinstance(value, (str, int, float, dict)) else str(value)
    output = getattr(event, "output", None)
    if output is not None:
        record["output"] = str(getattr(output, "raw", output))[:4000]
    return record


class LocalTraceLog:
    """Context manager appending CrewAI events to a JSONL file."""

    def __init__(self, symbol: str, traces_dir: Path = DEFAULT_TRACES):
        stamp = datetime.now(ET).strftime("%Y-%m-%d-%H%M%S")
        self.path = Path(traces_dir) / f"{stamp}-{symbol.upper()}.jsonl"
        self._lock = threading.Lock()
        self._handlers = []

    def _write(self, record: dict) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=True, default=str) + "\n")

    def handle(self, source, event) -> None:
        try:
            self._write(_event_record(event))
        except Exception:
            pass  # tracing must never break a run

    def __enter__(self) -> "LocalTraceLog":
        try:
            from crewai.events import crewai_event_bus
            from crewai.events.types import llm_events, task_events, tool_usage_events

            modules = (task_events, llm_events, tool_usage_events)
            for name in _EVENT_TYPES:
                event_cls = next(
                    (getattr(m, name) for m in modules if hasattr(m, name)), None
                )
                if event_cls is not None:
                    crewai_event_bus.on(event_cls)(self.handle)
                    self._handlers.append(event_cls)
        except Exception:
            pass  # older/newer CrewAI without event bus: log stays empty
        self._write({"ts": datetime.now(ET).isoformat(timespec="milliseconds"),
                     "event": "TraceLogStarted", "path": str(self.path)})
        return self

    def __exit__(self, *exc) -> None:
        self._write({"ts": datetime.now(ET).isoformat(timespec="milliseconds"),
                     "event": "TraceLogFinished"})
