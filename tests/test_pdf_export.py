"""PDF export: trace JSONL and report Markdown to valid PDF bytes."""

import json

import pytest

from src.pdf_export import export_pdf, latest_file, trace_to_lines, write_pdf


def test_write_pdf_valid_header(tmp_path):
    out = write_pdf(["Hello (world)", "x" * 300], tmp_path / "a.pdf")
    data = out.read_bytes()
    assert data.startswith(b"%PDF-1.4")
    assert data.rstrip().endswith(b"%%EOF")
    assert b"Hello \\(world\\)" in data


def test_trace_export(tmp_path):
    trace = tmp_path / "2026-12-23-134102-NVDA.jsonl"
    trace.write_text("\n".join(json.dumps(r) for r in [
        {"ts": "2026-12-23T13:41:02", "event": "TraceLogStarted"},
        {"ts": "2026-12-23T13:41:03", "event": "ToolUsageStartedEvent",
         "agent_role": "Warren Buffett — Value & Moat Screening",
         "tool_name": "tiger_market_data"},
        {"ts": "2026-12-23T13:42:00", "event": "TaskCompletedEvent",
         "agent_role": "Warren Buffett", "output": "Brief text"},
    ]))
    lines = trace_to_lines(trace)
    assert any("tiger_market_data" in line for line in lines)
    assert any("Brief text" in line for line in lines)
    out = export_pdf(trace)
    assert out.suffix == ".pdf" and out.read_bytes().startswith(b"%PDF")


def test_report_export_and_latest(tmp_path):
    report = tmp_path / "2026-12-23-1400-NVDA.md"
    report.write_text("# NVDA\n\nBullish brief.\n")
    out = export_pdf(report, tmp_path / "out.pdf")
    assert out.exists()
    assert latest_file(tmp_path, "*.md") == report
    with pytest.raises(FileNotFoundError):
        latest_file(tmp_path, "*.jsonl")
    with pytest.raises(ValueError, match="Unsupported"):
        export_pdf(tmp_path / "x.docx")
