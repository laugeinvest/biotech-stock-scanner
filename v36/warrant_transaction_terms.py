"""Extract explicitly labelled warrant transaction terms from SEC narrative.

The output is a source-backed candidate requiring exhibit/subsequent-filing
review. It is not automatically added to an outstanding warrant balance.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


@dataclass(frozen=True)
class WarrantTransactionTerms:
    event_date: str | None
    prior_warrants_exercised: str | None
    prior_exercise_price: str | None
    gross_proceeds: str | None
    series_a_warrant_shares: str | None
    series_b_warrant_shares: str | None
    new_warrant_exercise_price: str | None
    series_a_term: str | None
    series_b_term: str | None
    placement_agent_warrant_shares: str | None
    placement_agent_exercise_price: str | None
    placement_agent_term: str | None
    source_url: str
    status: str = "EXPLICIT_NARRATIVE_TERMS_REQUIRES_EXHIBIT_REVIEW"


def _capture(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, flags=re.I | re.S)
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else None


def extract_warrant_transaction_terms(
    source: str,
    *,
    source_url: str,
    section_heading: str = "Warrant Exercises and Issuance of New Warrants",
) -> WarrantTransactionTerms:
    """Extract clearly labelled terms from a bounded subsequent-event section."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be non-empty filing HTML or text")
    parsed = urlsplit(source_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("source_url must be HTTPS")
    parser = _VisibleText()
    parser.feed(source)
    text = re.sub(r"\s+", " ", " ".join(parser.parts))
    heading = re.search(re.escape(section_heading), text, flags=re.I)
    if not heading:
        raise LookupError("warrant transaction section heading not found")
    section = text[heading.end():heading.end() + 5000]
    next_note = re.search(r"\bNote\s+\d+\.", section, flags=re.I)
    next_item = re.search(r"\bItem\s+\d+\.", section, flags=re.I)
    boundaries = [m.start() for m in (next_note, next_item) if m]
    if boundaries:
        section = section[:min(boundaries)]

    return WarrantTransactionTerms(
        event_date=_capture(r"On\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})", section),
        prior_warrants_exercised=_capture(
            r"Prior Warrants.{0,220}?aggregate of\s+([\d,]+)\s+shares",
            section,
        ),
        prior_exercise_price=_capture(
            r"reduced exercise price equal to\s+(\$\s*[\d,.]+)\s+per share", section
        ),
        gross_proceeds=_capture(
            r"gross proceeds.{0,100}?approximately\s+(\$\s*[\d,.]+\s*(?:million|thousand))",
            section,
        ),
        series_a_warrant_shares=_capture(
            r"Series A Warrants?.{0,180}?up to an aggregate of\s+([\d,]+)\s+shares",
            section,
        ),
        series_b_warrant_shares=_capture(
            r"Series B Warrants?.{0,180}?up to an aggregate of\s+([\d,]+)\s+shares",
            section,
        ),
        new_warrant_exercise_price=_capture(
            r"New Warrants?.{0,350}?exercise price of\s+(\$\s*[\d,.]+)\s+per share",
            section,
        ),
        series_a_term=_capture(
            r"Series A Warrants?(?:(?!Series B).){0,350}?term of exercise equal to\s+([^.;,]+)", section
        ),
        series_b_term=_capture(
            r"Series B Warrants?(?:(?!Series A).){0,350}?term of exercise equal to\s+([^.;,]+)", section
        ),
        placement_agent_warrant_shares=_capture(
            r"warrants? to purchase up to an aggregate of\s+([\d,]+)\s+shares.{0,100}?\(the\s+[\\"“]?PA Warrants?",
            section,
        ),
        placement_agent_exercise_price=_capture(
            r"PA Warrants?.{0,300}?exercise price of\s+(\$\s*[\d,.]+)\s+per share",
            section,
        ),
        placement_agent_term=_capture(
            r"PA Warrants?.{0,250}?term of\s+([^.;,]+)", section
        ),
        source_url=source_url,
    )
