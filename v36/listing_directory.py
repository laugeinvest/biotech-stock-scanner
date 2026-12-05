"""Provider-neutral exchange listing-directory normalization.

Adapters for ASX, TSX, LSE and other venues can map their official directory rows to
this contract. Issuer grouping requires a source-stable issuer key; names alone are
never used to merge listings.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from .adapters import AdapterBatch
from .issuers import Issuer, Listing

@dataclass(frozen=True)
class ListingDirectoryRecord:
    issuer_source_id: str
    legal_name: str
    ticker: str
    exchange_mic: str
    country: str
    currency: str
    source_url: str
    security_type: str = "COMMON"
    isin: str | None = None
    is_primary: bool = False

def build_listing_directory_batch(records: tuple[ListingDirectoryRecord,...], source_name: str,
                                  market: str, source_url: str,
                                  retrieved_at: datetime | None = None) -> AdapterBatch:
    if not source_name.strip() or not market.strip() or not source_url.startswith("https://"):
        raise ValueError("source name, market and HTTPS source URL are required")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    grouped={}
    invalid=set()
    warnings=[]
    for row in records:
        try:
            listing=Listing(row.ticker,row.exchange_mic,row.country,row.currency,
                security_type=row.security_type,isin=row.isin,is_primary=row.is_primary)
            if not row.issuer_source_id.strip() or not row.legal_name.strip() or not row.source_url.startswith("https://"):
                raise ValueError("issuer source ID, legal name and HTTPS source URL are required")
        except (AttributeError,ValueError) as exc:
            warnings.append(f"Invalid listing-directory row skipped: {exc}")
            continue
        key=row.issuer_source_id.strip()
        if key in invalid:
            continue
        bucket=grouped.setdefault(key,{"name":row.legal_name.strip(),"listings":[],"urls":[]})
        if bucket["name"]!=row.legal_name.strip():
            warnings.append(f"Conflicting legal names for source issuer key {key}; issuer excluded")
            grouped.pop(key,None)
            invalid.add(key)
            continue
        bucket["listings"].append(listing)
        bucket["urls"].append(row.source_url)
    issuers=[]
    for source_id,bucket in sorted(grouped.items()):
        listings=bucket["listings"]
        keys=[item.listing_key for item in listings]
        if len(keys)!=len(set(keys)):
            warnings.append(f"Duplicate listing rows for source issuer key {source_id}; issuer excluded")
            continue
        if sum(item.is_primary for item in listings)!=1:
            warnings.append(f"Source issuer key {source_id} does not have exactly one primary listing; issuer excluded")
            continue
        # The source identifier is namespaced to prevent collisions between directories.
        issuer_id=f"directory:{market.upper()}:{source_id}"
        issuers.append(Issuer(issuer_id,bucket["name"],"ZZ",listings=tuple(listings)))
    warnings.append("Issuer legal domicile is not inferred from listing venue; ZZ means unknown")
    return AdapterBatch(source_name,market.upper(),retrieved_at,source_url,tuple(issuers),tuple(warnings))



def listing_directory_identifiers(records: tuple[ListingDirectoryRecord,...], market: str):
    """Emit ISIN identifiers only where the official directory supplied a valid ISIN."""
    from .issuer_identifiers import IssuerIdentifier
    identifiers=[]
    for row in records:
        if not row.isin:
            continue
        issuer_id=f"directory:{market.upper()}:{row.issuer_source_id.strip()}"
        identifiers.append(IssuerIdentifier(issuer_id,"ISIN",row.isin,row.source_url,True))
    return tuple(identifiers)
