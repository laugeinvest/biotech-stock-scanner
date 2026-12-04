"""Source-neutral issuer import gate for the V35 global universe.

Adapters translate official registry payloads into IssuerRecord objects. This
module validates and deduplicates legal issuers without treating tickers or
ISINs as issuer identity. It deliberately does not claim a market is covered.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from v35.core import Issuer, Listing, SourceEvidence
from v35.identity import IdentityError, IssuerIdentifiers, canonical_issuer_key


@dataclass(frozen=True)
class IssuerRecord:
    issuer: Issuer
    identifiers: IssuerIdentifiers
    listing: Listing
    evidence: SourceEvidence


@dataclass
class ImportReport:
    issuers: dict[str, Issuer] = field(default_factory=dict)
    listings: dict[tuple, Listing] = field(default_factory=dict)
    accepted_records: int = 0
    rejected_records: list[dict[str, str]] = field(default_factory=list)
    duplicate_issuer_records: int = 0
    duplicate_listing_records: int = 0

    @property
    def unique_issuer_count(self) -> int:
        return len(self.issuers)

    @property
    def unique_listing_count(self) -> int:
        return len(self.listings)


def normalize_issuer_records(records: Iterable[IssuerRecord]) -> ImportReport:
    """Validate official-source records and deduplicate issuer/listing layers.

    A record is accepted only with an authoritative issuer identifier, a
    matching listing issuer, a non-empty legal name/ticker, and HTTPS source
    provenance. Invalid records are reported, never silently discarded.
    """
    report = ImportReport()
    for index, record in enumerate(records):
        try:
            issuer_id = canonical_issuer_key(record.identifiers)
            if not record.issuer.legal_name.strip():
                raise ValueError("legal_name is required")
            if not record.listing.ticker.strip():
                raise ValueError("listing ticker is required")
            if record.listing.issuer_id not in ("", issuer_id, record.issuer.issuer_id):
                raise ValueError("listing issuer_id conflicts with canonical issuer identity")
            if not record.evidence.source_name.strip():
                raise ValueError("evidence source_name is required")
            if not record.evidence.source_url.startswith("https://"):
                raise ValueError("evidence source_url must use HTTPS")

            issuer = Issuer(
                issuer_id=issuer_id,
                legal_name=record.issuer.legal_name.strip(),
                country_code=record.identifiers.country_code.upper(),
                lei=record.identifiers.lei,
                cik=(str(record.identifiers.cik).strip().zfill(10)
                     if record.identifiers.cik else record.issuer.cik),
                primary_exchange=record.issuer.primary_exchange,
                primary_ticker=record.issuer.primary_ticker,
                website=record.issuer.website,
            )
            listing = Listing(
                issuer_id=issuer_id,
                ticker=record.listing.ticker.strip().upper(),
                exchange_mic=(record.listing.exchange_mic.strip().upper()
                              if record.listing.exchange_mic else None),
                country_code=(record.listing.country_code or record.identifiers.country_code).upper(),
                currency=record.listing.currency,
                share_class=record.listing.share_class,
                listing_type=record.listing.listing_type,
                is_primary=record.listing.is_primary,
            )
            listing_key = (
                listing.issuer_id, listing.ticker, listing.exchange_mic,
                listing.share_class, listing.listing_type,
            )

            existing = report.issuers.get(issuer_id)
            if existing and existing.legal_name.casefold() != issuer.legal_name.casefold():
                raise ValueError("conflicting legal names for the same authoritative issuer ID")
            if existing:
                report.duplicate_issuer_records += 1
            else:
                report.issuers[issuer_id] = issuer

            if listing_key in report.listings:
                report.duplicate_listing_records += 1
            else:
                report.listings[listing_key] = listing
            report.accepted_records += 1
        except (IdentityError, AttributeError, TypeError, ValueError) as exc:
            report.rejected_records.append({
                "record_index": str(index),
                "reason": str(exc),
            })
    return report
