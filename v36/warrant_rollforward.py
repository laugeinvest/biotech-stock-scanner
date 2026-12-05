"""Evidence-aware warrant movement reconciliation.

This module reconciles reported warrant counts only. It does not infer that
exercise proceeds were received, that underlying shares were issued, or that a
warrant is legally outstanding without source-document review.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable
from urllib.parse import urlsplit


MOVEMENT_TYPES = {
    "OPENING_BALANCE",
    "ISSUED",
    "EXERCISED",
    "EXPIRED",
    "CANCELLED",
    "CLOSING_BALANCE",
}


@dataclass(frozen=True)
class WarrantMovement:
    event_id: str
    series_id: str
    movement_type: str
    quantity: int
    event_date: date
    source_url: str


@dataclass(frozen=True)
class WarrantRollforwardResult:
    series_id: str
    opening_balance: int | None
    issued: int
    exercised: int
    expired: int
    cancelled: int
    calculated_closing_balance: int | None
    reported_closing_balance: int | None
    variance: int | None
    reconciled: bool
    unresolved_reasons: tuple[str, ...]


def reconcile_warrant_series(
    series_id: str,
    movements: Iterable[WarrantMovement],
) -> WarrantRollforwardResult:
    """Reconcile one warrant series; fail closed on missing/duplicate evidence."""
    if not isinstance(series_id, str) or not series_id.strip():
        raise ValueError("series_id must be non-empty")

    rows = tuple(movements)
    reasons: list[str] = []
    ids: set[str] = set()
    selected: list[WarrantMovement] = []

    for row in rows:
        if row.series_id != series_id:
            continue
        if not isinstance(row.event_id, str) or not row.event_id.strip():
            reasons.append("MISSING_EVENT_ID")
            continue
        if row.event_id in ids:
            reasons.append("DUPLICATE_EVENT_ID")
            continue
        ids.add(row.event_id)
        if row.movement_type not in MOVEMENT_TYPES:
            reasons.append("UNKNOWN_MOVEMENT_TYPE")
            continue
        if not isinstance(row.quantity, int) or isinstance(row.quantity, bool) or row.quantity < 0:
            reasons.append("INVALID_QUANTITY")
            continue
        if not isinstance(row.event_date, date):
            reasons.append("INVALID_EVENT_DATE")
            continue
        parsed = urlsplit(row.source_url or "")
        if parsed.scheme != "https" or not parsed.hostname:
            reasons.append("INVALID_SOURCE_URL")
            continue
        selected.append(row)

    opening_rows = [r for r in selected if r.movement_type == "OPENING_BALANCE"]
    closing_rows = [r for r in selected if r.movement_type == "CLOSING_BALANCE"]
    if len(opening_rows) != 1:
        reasons.append("REQUIRES_EXACTLY_ONE_OPENING_BALANCE")
    if len(closing_rows) > 1:
        reasons.append("MULTIPLE_CLOSING_BALANCES")

    opening = opening_rows[0].quantity if len(opening_rows) == 1 else None
    reported = closing_rows[0].quantity if len(closing_rows) == 1 else None

    for r in selected:
        if opening_rows and r.event_date < opening_rows[0].event_date and r.movement_type not in {"OPENING_BALANCE"}:
            reasons.append("MOVEMENT_PRECEDES_OPENING_BALANCE")
        if closing_rows and r.event_date > closing_rows[0].event_date and r.movement_type != "CLOSING_BALANCE":
            reasons.append("MOVEMENT_AFTER_CLOSING_BALANCE")

    totals = {
        kind: sum(r.quantity for r in selected if r.movement_type == kind)
        for kind in ("ISSUED", "EXERCISED", "EXPIRED", "CANCELLED")
    }
    calculated = None
    variance = None
    if opening is not None:
        calculated = opening + totals["ISSUED"] - totals["EXERCISED"] - totals["EXPIRED"] - totals["CANCELLED"]
        if calculated < 0:
            reasons.append("NEGATIVE_CALCULATED_CLOSING_BALANCE")
    if calculated is not None and reported is not None:
        variance = reported - calculated
        if variance != 0:
            reasons.append("REPORTED_CLOSING_BALANCE_MISMATCH")
    else:
        reasons.append("MISSING_REPORTED_CLOSING_BALANCE")

    reasons = list(dict.fromkeys(reasons))
    reconciled = not reasons and calculated is not None and reported is not None
    return WarrantRollforwardResult(
        series_id=series_id,
        opening_balance=opening,
        issued=totals["ISSUED"],
        exercised=totals["EXERCISED"],
        expired=totals["EXPIRED"],
        cancelled=totals["CANCELLED"],
        calculated_closing_balance=calculated,
        reported_closing_balance=reported,
        variance=variance,
        reconciled=reconciled,
        unresolved_reasons=tuple(reasons),
    )
