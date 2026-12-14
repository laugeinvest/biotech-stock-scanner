"""V36 US SEC issuer-universe daily intake scan.

This is an operational discovery snapshot, not a biotech-only shortlist or investment
score. The SEC ticker association file does not itself prove biotech status or listing
completeness. Later V36 stages must enrich and verify each issuer.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from v36.sec_edgar import SecEdgarAdapter

TZ = ZoneInfo("Europe/Copenhagen")


def should_run_scheduled(now: datetime) -> bool:
    """Accept the daily scheduled invocation at or after 08:00 Copenhagen time.

    GitHub's scheduled event may be delayed. The workflow is scheduled once at
    07:00 UTC, which is 08:00 CET or 09:00 CEST. A delayed invocation remains
    valid; the workflow concurrency group prevents overlapping runs.
    """
    if now.tzinfo is None:
        raise ValueError("Scheduled scan time must be timezone-aware")
    return now.astimezone(TZ).hour >= 8


def build_listing_rows(issuers):
    rows = []
    for issuer in issuers:
        for listing in issuer.listings:
            rows.append({
                "issuer_id": issuer.issuer_id,
                "legal_name": issuer.legal_name,
                "domicile": issuer.domicile,
                "ticker": listing.ticker,
                "exchange": listing.exchange,
                "country": listing.country,
                "currency": listing.currency,
                "security_type": listing.security_type,
                "isin": listing.isin or "",
                "is_primary": str(bool(listing.is_primary)).lower(),
                "source": "SEC EDGAR company_tickers_exchange",
            })
    return sorted(rows, key=lambda row: (row["issuer_id"], row["ticker"], row["exchange"]))


def write_snapshot(rows, warnings, output_dir: Path, retrieved_at: datetime):
    output_dir.mkdir(parents=True, exist_ok=True)
    day = retrieved_at.astimezone(TZ).date().isoformat()
    csv_path = output_dir / f"v36_us_sec_universe_{day}.csv"
    json_path = output_dir / f"v36_us_sec_universe_{day}.json"
    fields = [
        "issuer_id", "legal_name", "domicile", "ticker", "exchange", "country",
        "currency", "security_type", "isin", "is_primary", "source",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "scanner_version": "V36",
        "scan_type": "US_SEC_ISSUER_UNIVERSE_INTAKE",
        "retrieved_at": retrieved_at.astimezone(timezone.utc).isoformat(),
        "local_date": day,
        "issuer_count": len({row["issuer_id"] for row in rows}),
        "listing_count": len(rows),
        "source": "https://www.sec.gov/files/company_tickers_exchange.json",
        "status": "SUCCESS" if rows else "EMPTY",
        "warnings": list(warnings) + [
            "This is the SEC issuer/ticker discovery universe, not a biotech-only result set.",
            "SEC ticker associations may be incomplete or stale and do not establish legal domicile.",
            "No opportunity score, clinical conclusion, runway, dilution clearance or trade signal is produced by this intake step.",
        ],
        "csv_file": csv_path.name,
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return csv_path, json_path, summary


def run(output_dir: Path, user_agent: str):
    adapter = SecEdgarAdapter(user_agent=user_agent)
    batch = adapter.fetch_issuers()
    rows = build_listing_rows(batch.issuers)
    csv_path, json_path, summary = write_snapshot(
        rows, batch.warnings, output_dir, batch.retrieved_at
    )
    print(json.dumps({"summary": summary, "csv": str(csv_path), "json": str(json_path)}, indent=2))
    if not rows:
        raise RuntimeError("SEC issuer universe returned zero valid listings")
    return summary


def main():
    parser = argparse.ArgumentParser(description="Run V36 US SEC issuer-universe intake")
    parser.add_argument("--output-dir", default="reports/v36-us-daily")
    parser.add_argument("--scheduled", action="store_true",
                        help="Scheduled run: execute at or after 08:00 Copenhagen time")
    args = parser.parse_args()
    if args.scheduled and not should_run_scheduled(datetime.now(TZ)):
        print("Skipping scheduled scan before 08:00 Europe/Copenhagen.")
        return
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent:
        raise SystemExit("Set SEC_USER_AGENT to an identifying application name and monitored contact email.")
    run(Path(args.output_dir), user_agent)


if __name__ == "__main__":
    main()
