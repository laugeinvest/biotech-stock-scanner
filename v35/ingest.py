"""Persist validated issuer imports with identity and source provenance."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from v35.core import evidence_id
from v35.identity import canonical_issuer_key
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

    A row is eligible only if it independently passes validation and agrees
    with the batch's canonical issuer record. This prevents a rejected
    conflicting-name duplicate from borrowing another row's accepted ID.
    """
    records = list(records)
    normalized = normalize_issuer_records(records)
    report = PersistReport(rejected_records=list(normalized.rejected_records))
    accepted: list[tuple[IssuerRecord, str]] = []

    for index, record in enumerate(records):
        single = normalize_issuer_records([record])
        if single.rejected_records:
            continue
        try:
            issuer_id = canonical_issuer_key(record.identifiers)
        except Exception:
            continue
        batch_issuer = normalized.issuers.get(issuer_id)
        row_issuer = single.issuers.get(issuer_id)
        if batch_issuer is None or row_issuer is None:
            continue
        if batch_issuer.legal_name.casefold() != row_issuer.legal_name.casefold():
            continue
        accepted.append((record, issuer_id))

    failed_issuers: set[str] = set()
    for issuer_id, issuer in normalized.issuers.items():
        matching = next((record for record, key in accepted if key == issuer_id), None)
        if matching is None:
            continue
        try:
            store.upsert_identified_issuer(issuer, matching.identifiers)
            report.persisted_issuers += 1
        except Exception as exc:
            failed_issuers.add(issuer_id)
            report.persistence_errors.append({"issuer_id": issuer_id, "reason": str(exc)})

    persisted_listing_keys = set()
    persisted_evidence_ids = set()
    for record, issuer_id in accepted:
        if issuer_id in failed_issuers:
            continue
        raw_listing = record.listing
        listing_key = (
            issuer_id,
            raw_listing.ticker.strip().upper(),
            raw_listing.exchange_mic.strip().upper() if raw_listing.exchange_mic else None,
            raw_listing.share_class,
            raw_listing.listing_type,
        )
        listing = normalized.listings.get(listing_key)
        if listing is None or listing_key in persisted_listing_keys:
            continue
        try:
            store.upsert_listing(listing)
            persisted_listing_keys.add(listing_key)
            report.persisted_listings += 1
            eid = evidence_id(record.evidence)
            store.add_evidence(eid, record.evidence)
            if eid not in persisted_evidence_ids:
                persisted_evidence_ids.add(eid)
                report.persisted_evidence += 1
            report.accepted_records += 1
        except Exception as exc:
            report.persistence_errors.append({"issuer_id": issuer_id, "reason": str(exc)})
    return report
