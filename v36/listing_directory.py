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

# ISO 4217 codes used by current and historical exchange listings. This
# deliberately rejects syntactically plausible but unknown three-letter codes.
_ISO4217_CODES=set("""AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD
BIF BMD BND BOB BRL BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE
CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD
HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW
KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR
MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN
PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP
STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS
VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL XDR""".split())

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
            if row.currency not in _ISO4217_CODES:
                raise ValueError(f"unknown ISO 4217 currency code: {row.currency}")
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


def parse_listing_directory_csv(payload: bytes, field_map: dict[str,str], source_url: str,
                                default_security_type: str="COMMON") -> tuple[ListingDirectoryRecord,...]:
    """Parse an official directory CSV using explicit provider-specific column mapping."""
    import csv
    from io import StringIO
    if not isinstance(payload,bytes) or not payload:
        raise ValueError("listing CSV payload must be non-empty bytes")
    if not source_url.startswith("https://"):
        raise ValueError("listing CSV source URL must be HTTPS")
    required={"issuer_source_id","legal_name","ticker","exchange_mic","country","currency"}
    if not isinstance(field_map,dict) or not required.issubset(field_map):
        raise ValueError(f"field_map must define {sorted(required)}")
    try:
        text=payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("listing CSV must be UTF-8 or UTF-8 with BOM") from exc
    # Some provider exports are delivered with escaped line separators rather
    # than physical newlines; normalize only when no real row break exists.
    if "\\n" in text and "\n" not in text:
        text=text.replace("\\r\\n","\n").replace("\\n","\n")
    reader=csv.DictReader(StringIO(text))
    records=[]
    for row_number,row in enumerate(reader,start=2):
        def get(name,default=""):
            column=field_map.get(name)
            return str(row.get(column) or default).strip() if column else default
        primary_raw=get("is_primary","false").casefold()
        if primary_raw not in {"true","false","1","0","yes","no","y","n"}:
            raise ValueError(f"invalid is_primary value on CSV row {row_number}")
        required_values={name:get(name) for name in required}
        if any(not value for value in required_values.values()):
            # Keep malformed provider rows visible to the normalizer as invalid
            # records rather than silently accepting empty identity fields.
            records.append(ListingDirectoryRecord(
                issuer_source_id=required_values["issuer_source_id"],
                legal_name=required_values["legal_name"],
                ticker=required_values["ticker"],
                exchange_mic=required_values["exchange_mic"],
                country=required_values["country"],
                currency=required_values["currency"],
                source_url=source_url,
                security_type=get("security_type",default_security_type) or default_security_type,
                isin=get("isin") or None,
                is_primary=primary_raw in {"true","1","yes","y"},
            ))
            continue
        records.append(ListingDirectoryRecord(
            issuer_source_id=get("issuer_source_id"),
            legal_name=get("legal_name"),
            ticker=get("ticker"),
            exchange_mic=get("exchange_mic"),
            country=get("country"),
            currency=get("currency"),
            source_url=source_url,
            security_type=get("security_type",default_security_type) or default_security_type,
            isin=get("isin") or None,
            is_primary=primary_raw in {"true","1","yes","y"},
        ))
    return tuple(records)
