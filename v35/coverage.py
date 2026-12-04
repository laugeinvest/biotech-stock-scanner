"""Evidence-based market coverage gates for the V35 global universe.

A market is not considered covered merely because an adapter or landing-page
URL exists. Promotion requires unique issuer samples, primary-source evidence,
and a passing live connector check.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable
import json

REQUIRED_MARKETS = ("US", "EU", "JP", "CA", "AU", "UK")
MIN_ISSUERS_PER_MARKET = 20


@dataclass(frozen=True)
class IssuerSample:
    market: str
    issuer_id: str
    legal_name: str
    primary_listing: str
    source_url: str
    source_document_id: str | None = None
    live_verified: bool = False


@dataclass(frozen=True)
class MarketEvidence:
    market: str
    adapter_status: str
    live_test_status: str
    source_name: str
    source_url: str


def evaluate_global_coverage(
    samples: Iterable[IssuerSample],
    evidence: Iterable[MarketEvidence],
    minimum_per_market: int = MIN_ISSUERS_PER_MARKET,
) -> dict:
    samples = list(samples)
    evidence_by_market = {e.market: e for e in evidence}
    report = {"minimum_per_market": minimum_per_market, "markets": {}, "global_ready": False}
    all_ready = True

    for market in REQUIRED_MARKETS:
        rows = [s for s in samples if s.market == market]
        unique_ids = {s.issuer_id for s in rows if s.issuer_id}
        valid_rows = [
            s for s in rows
            if s.issuer_id and s.legal_name and s.primary_listing
            and s.source_url.startswith("https://") and s.live_verified
        ]
        ev = evidence_by_market.get(market)
        adapter_ready = bool(ev and ev.adapter_status == "IMPLEMENTED"
                             and ev.live_test_status == "PASS"
                             and ev.source_name and ev.source_url.startswith("https://"))
        ready = len(unique_ids) >= minimum_per_market and len(valid_rows) >= minimum_per_market and adapter_ready
        if not ready:
            all_ready = False
        report["markets"][market] = {
            "sample_rows": len(rows),
            "unique_issuers": len(unique_ids),
            "primary_source_verified_issuers": len(valid_rows),
            "adapter_status": ev.adapter_status if ev else "MISSING",
            "live_test_status": ev.live_test_status if ev else "MISSING",
            "ready": ready,
            "gaps": _gaps(len(unique_ids), len(valid_rows), adapter_ready, minimum_per_market),
        }

    report["global_ready"] = all_ready
    return report


def _gaps(unique_count: int, verified_count: int, adapter_ready: bool, minimum: int) -> list[str]:
    gaps = []
    if unique_count < minimum:
        gaps.append(f"NEED_{minimum - unique_count}_MORE_UNIQUE_ISSUERS")
    if verified_count < minimum:
        gaps.append(f"NEED_{minimum - verified_count}_MORE_PRIMARY_SOURCE_VERIFIED_ISSUERS")
    if not adapter_ready:
        gaps.append("ADAPTER_OR_LIVE_TEST_NOT_VERIFIED")
    return gaps


def report_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True)
