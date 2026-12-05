"""Conservative period-end common-share-count candidate reconciliation."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from .sec_metrics import MetricCandidate

@dataclass(frozen=True)
class ShareCountPosition:
    shares: int | None
    as_of: str | None
    concept: str | None
    source_urls: tuple[str,...]
    accession_numbers: tuple[str,...]
    status: str
    warning: str

def reconcile_share_count(candidates: tuple[MetricCandidate,...]) -> ShareCountPosition:
    rows=[row.fact for row in candidates if row.metric=="shares"]
    if not rows:
        return ShareCountPosition(None,None,None,(),(),"UNKNOWN","No eligible period-end common-share count found")
    dates={row.end for row in rows}
    if len(dates)!=1:
        return ShareCountPosition(None,None,None,(),(),"AMBIGUOUS","Share-count candidates span multiple reporting dates")
    units={row.unit for row in rows}
    if units!={"shares"}:
        return ShareCountPosition(None,next(iter(dates)),None,(),(),"INCOMPARABLE","Share-count candidates have incompatible units")
    concepts={row.concept for row in rows}
    if len(concepts)!=1:
        return ShareCountPosition(None,next(iter(dates)),None,
            tuple(dict.fromkeys(row.source_url for row in rows)),
            tuple(dict.fromkeys(row.accession_number for row in rows if row.accession_number)),
            "AMBIGUOUS","Multiple share-count concepts may represent different classes or definitions; they are not added")
    if any(row.value<0 or row.value!=row.value.to_integral_value() for row in rows):
        return ShareCountPosition(None,next(iter(dates)),next(iter(concepts)),(),(),"INVALID",
            "Share-count fact is negative or fractional")
    latest_filed=max((row.filed or "") for row in rows)
    latest=[row for row in rows if (row.filed or "")==latest_filed]
    values={row.value for row in latest}
    if len(values)!=1:
        return ShareCountPosition(None,next(iter(dates)),next(iter(concepts)),
            tuple(dict.fromkeys(row.source_url for row in latest)),
            tuple(dict.fromkeys(row.accession_number for row in latest if row.accession_number)),
            "AMBIGUOUS","Conflicting latest-filed share counts for the same date; inspect filing context")
    chosen=latest[0]
    return ShareCountPosition(int(chosen.value),chosen.end,chosen.concept,
        tuple(dict.fromkeys(row.source_url for row in latest)),
        tuple(dict.fromkeys(row.accession_number for row in latest if row.accession_number)),
        "CANDIDATE","Latest filed period-end common-share count candidate; verify cover-page date and class scope")
