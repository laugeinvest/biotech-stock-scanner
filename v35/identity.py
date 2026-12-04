"""Conservative issuer identity keys; security/listing symbols never identify issuers."""
from __future__ import annotations

from dataclasses import dataclass
import re


class IdentityError(ValueError):
    """Raised when an issuer identity cannot be safely resolved."""


@dataclass(frozen=True)
class IssuerIdentifiers:
    country_code: str
    lei: str | None = None
    cik: str | None = None
    edinet_code: str | None = None
    japan_corporate_number: str | None = None
    companies_house_number: str | None = None
    sedar_issuer_id: str | None = None
    asx_issuer_code: str | None = None
    # Tickers, ISINs and exchange symbols intentionally do not appear here:
    # they identify securities/listings, not necessarily the legal issuer.


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = re.sub(r"\s+", "", str(value)).upper()
    return value or None


def canonical_issuer_key(ids: IssuerIdentifiers) -> str:
    """Return a source-qualified key using only issuer-level identifiers.

    Precedence is global LEI, then a jurisdiction-specific authoritative
    issuer identifier. A ticker or company name is never used as a merge key.
    """
    country = _clean(ids.country_code)
    if not country or len(country) != 2:
        raise IdentityError("country_code must be a two-letter code")

    lei = _clean(ids.lei)
    if lei:
        if not re.fullmatch(r"[A-Z0-9]{20}", lei):
            raise IdentityError("LEI must contain exactly 20 alphanumeric characters")
        return f"LEI:{lei}"

    candidates = (
        ("CIK", ids.cik, "US"),
        # Japan's 13-digit Corporate Number is cross-registry; EDINET code
        # identifies the filer within EDINET and is retained as a fallback.
        ("JP_CORP", ids.japan_corporate_number, "JP"),
        ("EDINET", ids.edinet_code, "JP"),
        ("UK_CH", ids.companies_house_number, "GB"),
        ("CA_SEDAR", ids.sedar_issuer_id, "CA"),
        ("AU_ASX", ids.asx_issuer_code, "AU"),
    )
    for namespace, raw, expected_country in candidates:
        value = _clean(raw)
        if value:
            if country != expected_country:
                raise IdentityError(f"{namespace} identifier conflicts with country_code={country}")
            if namespace == "CIK":
                if not value.isdigit():
                    raise IdentityError("CIK must be numeric")
                value = value.zfill(10)
            elif namespace == "JP_CORP" and not (value.isdigit() and len(value) == 13):
                raise IdentityError("Japan corporate number must contain 13 digits")
            elif namespace == "UK_CH" and not re.fullmatch(r"[A-Z0-9]{8}", value):
                raise IdentityError("Companies House number must contain 8 alphanumeric characters")
            return f"{namespace}:{value}"

    raise IdentityError("no authoritative issuer identifier; keep issuer provisional and unmerged")


def same_issuer(left: IssuerIdentifiers, right: IssuerIdentifiers) -> bool:
    """Only equal authoritative canonical keys establish identity."""
    try:
        return canonical_issuer_key(left) == canonical_issuer_key(right)
    except IdentityError:
        return False
