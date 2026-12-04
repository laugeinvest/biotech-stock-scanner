"""Persist validated issuer imports with identity and source provenance."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from v35.core import evidence_id
from v35.store import EvidenceStore
from v35.universe import IssuerRecord, normalize_issuer_records


@dataclass
class PersistReport:
    accepted_records: int = 0
    persisted_issuers: int = 0
    persisted_listings: int = 0
    persisted_evidence: int = 0
    rejected_records: list[dict[str, str]] = field(default_factory=list)
    persistence_errors: list[dict[str, str]] = field(default_factory=list)


def persist_issuer_records(store: EvidenceStore, records: Iterable[IssuerRecord]) -> PersistReport:
    """Validate, deduplicate, then persist issuer/listing/evidence records.

    Identity conflicts are reported as persistence errors. This method does
    not overwrite a different issuer identity or count failed rows as loaded.
    """
    records = list(records)
    normalized = normalize_issuer_records(records)
    report = PersistReport(rejected_records=list(normalized.rejected_records))
    # Preserve the input-to-normalized mapping so each unique issuer can be
    # written once, while every distinct listing and its provenance are saved.
    accepted = []
    for index, record in enumerate(records):
        if index < len(records):
            try:
                from v35.identity import canonical_issuer_key
                key = canonical_issuer_key(record.identifiers)
                if key in normalized.issuers:
                    accepted.append((record, key))
            except Exception:
                continue

    for issuer_id, issuer in normalized.issuers.items():
        matching = next((record for record, key in accepted if key == issuer_id), None)
        if matching is None:
            continue
        try:
            store.upsert_identified_issuer(issuer, matching.identifiers)
            report.persisted_issuers += 1
        except Exception as exc:
            report.persistence_errors.append({"issuer_id": issuer_id, "reason": str(exc)})

    persisted_listing_keys = set()
    for record, issuer_id in accepted:
        if issuer_id not in normalized.issuers:
            continue
        listing = next((item for item in normalized.listings.values()
                        if item.issuer_id == issuer_id
                        and item.ticker == record.listing.ticker.strip().upper()
                        and item.exchange_mic == (record.listing.exchange_mic.strip().upper()
                                                  if record.listing.exchange_mic else None)
                        and item.share_class == record.listing.share_class), None)
        if listing is None:
            continue
        listing_key = (listing.issuer_id, listing.ticker, listing.exchange_mic,
                       listing.share_class, listing.listing_type)
        if listing_key in persisted_listing_keys:
            continue
        try:
            store.upsert_listing(listing)
            report.persisted_listings += 1
            persisted_listing_keys.add(listing_key)
            eid = evidence_id(record.evidence)
            store.add_evidence(eid, record.evidence)
            report.persisted_evidence += 1
            report.accepted_records += 1
        except Exception as exc:
            report.persistence_errors.append({"issuer_id": issuer_id, "reason": str(exc)})
    return report
