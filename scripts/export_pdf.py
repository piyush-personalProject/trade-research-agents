"""Export trace/report to PDF.

  python scripts/export_pdf.py traces/2026-12-23-134102-NVDA.jsonl
  python scripts/export_pdf.py reports/2026-12-23-1400-NVDA.md
  python scripts/export_pdf.py --latest-trace
  python scripts/export_pdf.py --latest-report
  python scripts/export_pdf.py <input> --out out.pdf
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pdf_export import export_pdf, latest_file

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Export trace/report to PDF.")
    parser.add_argument("input", nargs="?", help="Trace .jsonl or report .md")
    parser.add_argument("--out", default=None, help="Output PDF path")
    parser.add_argument("--latest-trace", action="store_true")
    parser.add_argument("--latest-report", action="store_true")
    args = parser.parse_args()
    if args.latest_trace:
        input_path = latest_file(ROOT / "traces", "*.jsonl")
    elif args.latest_report:
        input_path = latest_file(ROOT / "reports", "*.md")
    elif args.input:
        input_path = Path(args.input)
    else:
        parser.error("give an input file, --latest-trace, or --latest-report")
    out = export_pdf(input_path, Path(args.out) if args.out else None)
    print(f"PDF written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
