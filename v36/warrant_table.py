"""Extract labelled warrant balance rows from SEC HTML tables.

The extractor preserves the filing's reported counts and period labels. It does
not infer movement causes or treat a reported balance table as a complete
instrument register.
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


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._table = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            if not self._table:
                self._table = True
                self.tables.append([])
                self._depth = 1
            else:
                self._depth += 1
        elif self._table and self._depth == 1 and tag == "tr":
            self._row = []
        elif self._table and self._depth == 1 and tag in {"td", "th"}:
            self._cell = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._table and self._depth == 1 and tag in {"td", "th"} and self._cell is not None:
            self._row.append(re.sub(r"\s+", " ", " ".join(self._cell)).strip())
            self._cell = None
        elif self._table and self._depth == 1 and tag == "tr" and self._row is not None:
            self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._table:
            self._depth -= 1
            if self._depth == 0:
                self._table = False

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data.strip())


def _integer(cell: str) -> int | None:
    value = cell.replace(",", "").replace(" ", "").strip()
    if not value or value in {"—", "-", "–"}:
        return None
    if not re.fullmatch(r"\(?\d+\)?", value):
        return None
    return int(value.strip("()"))


def extract_warrant_balance_table(
    html: str,
    *,
    current_period: str = "September 30, 2026",
    prior_period: str = "December 31, 2025",
) -> WarrantBalanceTable:
    """Extract the table whose header and rows match the requested periods."""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("filing HTML must be non-empty")
    parser = _TableParser()
    parser.feed(html)
    wanted_labels = {
        "liability classified warrants",
        "equity classified warrants",
        "private placement warrants",
        "pipe investor warrants",
        "august 2025 warrants",
        "july 2025 warrants",
        "june 2025 warrants",
        "february 2025 warrants",
        "july 2024 warrants",
        "january 2024 warrants",
        "public stockholders’ warrants",
        "public stockholders' warrants",
        "legacy warrants",
        "legacy seastar inc. warrants",
        "subtotal",
        "grand total",
    }
    for table in parser.tables:
        flattened = " ".join(cell for row in table for cell in row).lower()
        if current_period.lower() not in flattened or prior_period.lower() not in flattened:
            continue
        rows: list[WarrantBalanceRow] = []
        active_section = ""
        for cells in table:
            if not cells:
                continue
            label = next((cell.strip() for cell in cells if cell.strip()), "")
            normalized = label.lower()
            if normalized in {"liability classified warrants", "equity classified warrants"}:
                active_section = label
                continue
            if normalized not in wanted_labels:
                continue
            numbers = [n for cell in cells if (n := _integer(cell)) is not None]
            if len(numbers) < 2:
                continue
            full_label = f"{active_section}: {label}" if active_section and normalized not in {"subtotal", "grand total"} else label
            rows.append(WarrantBalanceRow(
                label=full_label,
                current_period=current_period,
                current_quantity=numbers[0],
                prior_period=prior_period,
                prior_quantity=numbers[1],
            ))
        if any(row.label.lower().endswith("grand total") for row in rows):
            return WarrantBalanceTable(current_period, prior_period, tuple(rows))
    raise LookupError("No matching warrant balance table with both requested periods")
