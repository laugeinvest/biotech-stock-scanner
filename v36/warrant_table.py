"""Conservative extractor for reported warrant balance tables in SEC HTML.

It preserves the filing's labels, period headers and reported quantities. It
does not infer movement causes, exercise prices, legal status or completeness
of the issuer's instrument register.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import re


@dataclass(frozen=True)
class WarrantBalanceRow:
    label: str
    current_period: str
    current_quantity: int
    prior_period: str
    prior_quantity: int


@dataclass(frozen=True)
class WarrantBalanceTable:
    current_period: str
    prior_period: str
    rows: tuple[WarrantBalanceRow, ...]
    status: str = "REPORTED_BALANCES_EXTRACTED_REQUIRES_FILING_VALIDATION"

    @property
    def grand_total(self) -> WarrantBalanceRow | None:
        return next((row for row in self.rows if _is_total(row.label, grand=True)), None)

    @property
    def arithmetic_checks(self) -> tuple[str, ...]:
        """Return basic checks; subtotal and grand total are never double-counted."""
        issues: list[str] = []
        labels = [row.label.casefold() for row in self.rows]
        if len(labels) != len(set(labels)):
            issues.append("DUPLICATE_ROW_LABELS_REVIEW_REQUIRED")
        total = self.grand_total
        if total is None:
            issues.append("GRAND_TOTAL_NOT_FOUND")
        else:
            section_subtotals = [r for r in self.rows if _is_total(r.label) and not _is_total(r.label, grand=True)]
            if section_subtotals:
                for period_attr, qty_attr in (("current_period", "current_quantity"), ("prior_period", "prior_quantity")):
                    values = [getattr(row, qty_attr) for row in section_subtotals]
                    if sum(values) != getattr(total, qty_attr):
                        issues.append(f"{qty_attr.upper()}_SUBTOTALS_DO_NOT_MATCH_GRAND_TOTAL")
                        break
        return tuple(dict.fromkeys(issues))


class _TableParser(HTMLParser):
    """Extract top-level HTML tables without merging nested-table cells."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._table_depth = 0
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            self._table_depth += 1
            if self._table_depth == 1:
                self.tables.append([])
        elif self._table_depth == 1 and tag == "tr":
            self._row = []
        elif self._table_depth == 1 and tag in {"td", "th"}:
            self._cell = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._table_depth == 1 and tag in {"td", "th"} and self._cell is not None:
            self._row.append(re.sub(r"\s+", " ", " ".join(self._cell)).strip())
            self._cell = None
        elif self._table_depth == 1 and tag == "tr" and self._row is not None:
            self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._table_depth:
            self._table_depth -= 1

    def handle_data(self, data):
        if self._table_depth == 1 and self._cell is not None:
            self._cell.append(data.strip())


_DATE = re.compile(
    r"(?i)(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}"
    r"|\b\d{1,2}/\d{1,2}/\d{4}\b"
)


def _integer(cell: str) -> int | None:
    value = cell.replace(",", "").replace(" ", "").strip()
    if not value or value in {"—", "-", "–", "N/A"}:
        return None
    if not re.fullmatch(r"\(?\d+\)?", value):
        return None
    return int(value.strip("()"))


def _is_total(label: str, grand: bool = False) -> bool:
    normalized = re.sub(r"[^a-z]", "", label.casefold().split(":")[-1])
    if grand:
        return normalized in {"grandtotal", "totalwarrants", "totalwarrantsoutstanding"}
    return normalized in {"subtotal", "total"}


def _header_periods(table: list[list[str]]) -> tuple[str, str] | None:
    cells = [cell for row in table[:8] for cell in row]
    periods: list[str] = []
    for cell in cells:
        for match in _DATE.finditer(cell):
            value = match.group(0)
            if value not in periods:
                periods.append(value)
    return (periods[0], periods[1]) if len(periods) >= 2 else None


def _row_label(cells: list[str]) -> str:
    for cell in cells:
        cleaned = re.sub(r"\s+", " ", cell).strip(" :")
        if cleaned and _integer(cleaned) is None and not _DATE.search(cleaned):
            return cleaned
    return ""


def extract_warrant_balance_table(
    html: str,
    *,
    current_period: str | None = "September 30, 2026",
    prior_period: str | None = "December 31, 2025",
) -> WarrantBalanceTable:
    """Extract a two-period warrant table; periods may be inferred from headers."""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("filing HTML must be non-empty")
    parser = _TableParser()
    parser.feed(html)
    for table in parser.tables:
        flattened = " ".join(cell for row in table for cell in row).casefold()
        if "warrant" not in flattened:
            continue
        detected = _header_periods(table)
        selected_current = current_period or (detected[0] if detected else None)
        selected_prior = prior_period or (detected[1] if detected else None)
        if not selected_current or not selected_prior:
            continue
        if selected_current.casefold() not in flattened or selected_prior.casefold() not in flattened:
            continue
        rows: list[WarrantBalanceRow] = []
        active_section = ""
        for cells in table:
            if not cells:
                continue
            label = _row_label(cells)
            normalized = label.casefold()
            if normalized in {"liability classified warrants", "equity classified warrants"}:
                active_section = label
                continue
            if not (("warrant" in normalized) or _is_total(label) or _is_total(label, grand=True)):
                continue
            numbers = [number for cell in cells if (number := _integer(cell)) is not None]
            if len(numbers) < 2:
                continue
            full_label = (
                f"{active_section}: {label}"
                if active_section and ("warrant" in normalized or _is_total(label))
                else label
            )
            rows.append(WarrantBalanceRow(
                label=full_label,
                current_period=selected_current,
                current_quantity=numbers[0],
                prior_period=selected_prior,
                prior_quantity=numbers[1],
            ))
        result = WarrantBalanceTable(selected_current, selected_prior, tuple(rows))
        if result.grand_total is not None:
            return result
    raise LookupError("No two-period warrant balance table with a reported grand total found")
