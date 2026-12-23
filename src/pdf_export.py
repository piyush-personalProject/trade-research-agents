"""Export local trace JSONL / watchlist report Markdown to PDF.

Pure-Python minimal PDF writer (no extra dependency): text pages with
Helvetica, wrapped lines, timeline summary for traces.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List

PAGE_W, PAGE_H = 595, 842  # A4 points
MARGIN, LINE_H, FONT_SIZE = 48, 14, 10
MAX_CHARS = 96
LINES_PER_PAGE = int((PAGE_H - 2 * MARGIN) / LINE_H)


def _wrap(line: str) -> List[str]:
    line = line.replace("\t", "    ")
    if len(line) <= MAX_CHARS:
        return [line]
    out, rest = [], line
    while len(rest) > MAX_CHARS:
        cut = rest.rfind(" ", 0, MAX_CHARS) or MAX_CHARS
        out.append(rest[:cut])
        rest = rest[cut:].lstrip()
    out.append(rest)
    return out


def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            .encode("latin-1", "replace").decode("latin-1"))


def write_pdf(lines: Iterable[str], out_path: Path) -> Path:
    """Write plain-text lines to a multi-page A4 PDF."""
    wrapped: List[str] = []
    for line in lines:
        wrapped.extend(_wrap(str(line)))
    pages = [wrapped[i:i + LINES_PER_PAGE]
             for i in range(0, max(len(wrapped), 1), LINES_PER_PAGE)] or [[]]

    objects: List[bytes] = []
    # 1 catalog, 2 pages, 3 font; page/content pairs after
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, page_lines in enumerate(pages):
        content_id = page_ids[i] + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>".encode()
        )
        stream = [f"BT /F1 {FONT_SIZE} Tf {MARGIN} {PAGE_H - MARGIN} Td {LINE_H} TL"]
        for j, line in enumerate(page_lines):
            if j:
                stream.append("T*")
            stream.append(f"({_escape(line)}) Tj")
        stream.append("ET")
        data = "\n".join(stream).encode("latin-1", "replace")
        objects.append(b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n"
                       + data + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{idx} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(out))
    return out_path


def trace_to_lines(path: Path) -> List[str]:
    lines = [f"Trade Research Agents — Trace Export", f"Source: {Path(path).name}", ""]
    records = []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if raw:
            try:
                records.append(json.loads(raw))
            except json.JSONDecodeError:
                records.append({"event": "Unparsed", "raw": raw})
    lines.append(f"Events: {len(records)}")
    lines.append("")
    lines.append("TIMELINE")
    lines.append("-" * 60)
    for r in records:
        bits = [str(r.get("ts", "")), str(r.get("event", ""))]
        for key in ("agent_role", "tool_name", "model", "error"):
            if r.get(key):
                bits.append(f"{key}={r[key]}")
        lines.append(" | ".join(bits))
    outputs = [r for r in records if r.get("output")]
    if outputs:
        lines += ["", "OUTPUTS", "-" * 60]
        for r in outputs:
            lines.append(f"[{r.get('agent_role', r.get('event', ''))}]")
            lines.extend(str(r["output"]).splitlines())
            lines.append("")
    return lines


def export_pdf(input_path: Path, out_path: Path = None) -> Path:
    input_path = Path(input_path)
    if input_path.suffix == ".jsonl":
        lines = trace_to_lines(input_path)
    elif input_path.suffix in (".md", ".txt", ".log"):
        lines = input_path.read_text(encoding="utf-8").splitlines()
    else:
        raise ValueError(f"Unsupported input {input_path.suffix}: use .jsonl, .md, .txt")
    out_path = Path(out_path) if out_path else input_path.with_suffix(".pdf")
    return write_pdf(lines, out_path)


def latest_file(directory: Path, pattern: str) -> Path:
    files = sorted(Path(directory).glob(pattern))
    if not files:
        raise FileNotFoundError(f"No {pattern} in {directory}")
    return files[-1]
