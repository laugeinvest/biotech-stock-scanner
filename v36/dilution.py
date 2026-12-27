"""Instrument ledger. Keyword hits never become share-count estimates."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from typing import Iterable
from .models import DilutionInstrument

@dataclass(frozen=True)
class DilutionSummary:
    disclosed_instruments: int
    known_underlying_shares: int | None
    fully_diluted_shares: int | None
    status: str
    limitations: tuple[str, ...]
    excluded_expired_instruments: int = 0
    registered_capacity: int | None = None
    drawn_capacity: int | None = None
    capacity_unit: str | None = None


def summarize_instruments(
    instruments: Iterable[DilutionInstrument],
    basic_shares: int | None,
    as_of: date | None = None,
) -> DilutionSummary:
    """Summarize disclosed potential shares without double-counting or guessing.

    This is a gross potential-share ledger, not GAAP diluted EPS or a treasury-stock
    capitalization. Expiry filtering is applied only when the caller supplies as_of.
    """
    items=list(instruments)
    if basic_shares is not None and basic_shares < 0:
        raise ValueError("basic shares cannot be negative")
    ids=[item.instrument_id for item in items if item.instrument_id]
    if len(ids)!=len(set(ids)):
        return DilutionSummary(len(items),None,None,"DUPLICATE_INSTRUMENT_IDS",
            ("Duplicate instrument IDs detected; records were not summed",))
    excluded=[item for item in items if as_of is not None and item.expiry is not None and item.expiry < as_of]
    active=[item for item in items if item not in excluded]
    if not items:
        return DilutionSummary(0,0,None,"NO_INSTRUMENTS_RECONCILED",
            ("No instrument-level evidence supplied",))
    if excluded and not active:
        return DilutionSummary(
            disclosed_instruments=len(items),
            known_underlying_shares=0,
            fully_diluted_shares=None,
            status="NO_ACTIVE_INSTRUMENTS",
            limitations=(
                "All disclosed instruments expired before the report date; no active potential shares were counted",
                "Fully diluted capitalization remains unavailable because the instrument ledger is not proof of complete issuer-wide disclosure",
            ),
            excluded_expired_instruments=len(excluded),
        )
    limitations=[]
    if excluded:
        limitations.append("Expired instruments excluded from potential-share total as of supplied date")
    if any(item.expiry is None for item in active):
        limitations.append("One or more active instruments have no disclosed expiry")
    if any(item.quantity is None for item in active):
        limitations.append("One or more active instrument quantities are unknown")
    if any(not item.verified for item in active):
        limitations.append("One or more active instruments are not verified against source documents")
    if any(item.strike_price is None for item in active):
        limitations.append("One or more active instruments have unknown strike prices")
    if any(item.cashless_exercise is None for item in active):
        limitations.append("Cashless exercise treatment is unknown for one or more active instruments")
    if any(item.cashless_exercise is True for item in active):
        limitations.append("Cashless exercise may reduce issued shares; gross underlying quantity is not net dilution")
    unsupported=[item for item in active if item.instrument_type.lower() not in {
        "warrant","option","stock_option","pre_funded_warrant"
    }]
    if unsupported:
        limitations.append("Convertibles, preferred securities and other instrument types need separate conversion logic")
    if basic_shares is None:
        limitations.append("Basic shares outstanding are missing")
    known_quantities=[item.quantity for item in active if item.quantity is not None]
    all_known=all(item.quantity is not None for item in active)
    all_verified=all(item.verified for item in active)
    all_strikes=all(item.strike_price is not None for item in active)
    cashless_known=all(item.cashless_exercise is not None for item in active)
    supported=not unsupported
    complete=bool(active) and all_known and all_verified and all_strikes and cashless_known and not any(
        item.cashless_exercise is True for item in active
    ) and supported and basic_shares is not None
    known=sum(known_quantities) if all_known else None
    fd=basic_shares+known if complete and known is not None else None
    status="GROSS_SHARE_LEDGER_COMPLETE" if complete else "PARTIAL_RECONCILIATION"
    if complete:
        limitations.append("Gross potential-share count only; not GAAP diluted EPS or treasury-stock-method capitalization")
    all_capacity_rows=[item for item in active if item.registered_capacity is not None or item.drawn_amount is not None]
    capacity_rows=[item for item in all_capacity_rows if item.verified]
    if len(capacity_rows) != len(all_capacity_rows):
        limitations.append("Unverified registered/drawn capacity excluded from reported capacity totals")
    # Diagnose unit ambiguity from every disclosed capacity row, including
    # unverified rows. Verification controls aggregation, not whether a missing
    # or mixed unit should be surfaced to reviewers.
    disclosed_capacity_units={item.capacity_unit for item in all_capacity_rows}
    if all_capacity_rows and (
        None in disclosed_capacity_units or len(disclosed_capacity_units)>1
    ):
        limitations.append("Registered/drawn capacity units are missing or mixed; capacity totals are not aggregated")
    capacity_units={item.capacity_unit for item in capacity_rows}
    capacity_unit=next(iter(capacity_units)) if len(capacity_units)==1 else None
    capacities=[item.registered_capacity for item in capacity_rows if item.registered_capacity is not None]
    drawn=[item.drawn_amount for item in capacity_rows if item.drawn_amount is not None]
    can_aggregate_capacity=bool(capacity_rows) and len(capacity_units)==1 and None not in capacity_units
    return DilutionSummary(
        len(items),known,fd,status,tuple(limitations),len(excluded),
        sum(capacities) if capacities and can_aggregate_capacity else None,
        sum(drawn) if drawn and can_aggregate_capacity else None,
        capacity_unit if can_aggregate_capacity else None,
    )
