"""Local trace log: JSONL writing, event records, cloud opt-in."""

import json
from types import SimpleNamespace

from src.trace_log import LocalTraceLog, _event_record, cloud_tracing_enabled


def test_cloud_tracing_off_by_default(monkeypatch):
    monkeypatch.delenv("CREWAI_CLOUD_TRACING", raising=False)
    assert cloud_tracing_enabled() is False
    monkeypatch.setenv("CREWAI_CLOUD_TRACING", "true")
    assert cloud_tracing_enabled() is True


def test_event_record_fields():
    event_cls = type("ToolUsageStartedEvent", (), {})
    event = event_cls()
    event.agent_role = "Warren Buffett"
    event.tool_name = "tiger_market_data"
    record = _event_record(event)
    assert record["agent_role"] == "Warren Buffett"
    assert record["tool_name"] == "tiger_market_data"
    assert record["ts"]


def test_trace_log_writes_jsonl(tmp_path):
    with LocalTraceLog("NVDA", traces_dir=tmp_path) as log:
        log.handle(None, SimpleNamespace(agent_role="Buffett"))
    lines = log.path.read_text().strip().splitlines()
    records = [json.loads(line) for line in lines]
    assert records[0]["event"] == "TraceLogStarted"
    assert records[-1]["event"] == "TraceLogFinished"
    assert any(r.get("agent_role") == "Buffett" for r in records)
    assert log.path.name.endswith("-NVDA.jsonl")
