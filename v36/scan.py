"""Command-line entry point for the isolated V36 universe pipeline.

Example:
  python -m v36.scan --input universe.json --output v36_report.json --as-of 2026-12-04
"""
from __future__ import annotations

import argparse
from datetime import date
import json

from v36.pipeline import scan_file


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the V36 biotech research pipeline")
    parser.add_argument("--input", required=True, help="Normalized issuer/trial JSON input")
    parser.add_argument("--output", required=True, help="Path for the JSON research report")
    parser.add_argument("--as-of", required=True, help="Date used for expiry and reporting (YYYY-MM-DD)")
    args = parser.parse_args()
    as_of = date.fromisoformat(args.as_of)
    report = scan_file(args.input, args.output, as_of)
    print(json.dumps({
        "as_of": report["as_of"],
        "issuer_count": report["issuer_count"],
        "trial_record_count": report["trial_record_count"],
        "readiness_counts": report["readiness_counts"],
        "trial_link_status_counts": report["trial_link_status_counts"],
        "output": args.output,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
