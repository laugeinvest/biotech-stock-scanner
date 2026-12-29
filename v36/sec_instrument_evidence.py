"""Source-linked SEC filing-body instrument review leads.

Keyword/context matches are deliberately not DilutionInstrument records. They
must be reconciled against complete offering terms and subsequent filings before
any quantity, outstanding balance, or dilution figure can be reported.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
import re
from urllib.parse import urlparse

from .sec_filing_evidence import MAX_FILING_BYTES
from .sec_submissions import SecFiling


@dataclass(frozen=True)
class SecInstrumentReviewLead:
    issuer_id: str
    instrument_type: str
    filing_form: str
    filing_date: str
    accession_number: str
    source_url: str
    excerpt: str
    status: str = "REVIEW_ONLY_NOT_RECONCILED"


_PATTERNS = {
    "WARRANT": re.compile(r"\b(?:pre[- ]funded\s+)?warrants?\b", re.IGNORECASE),
    "CONVERTIBLE": re.compile(r"\bconvertible\s+(?:notes?|debentures?|preferred\s+stock)\b", re.IGNORECASE),
    "ATM": re.compile(r"\b(?:at[- ]the[- ]market(?:\s+(?:offering|sales))?|ATM\s+offering)\b", re.IGNORECASE),
    "EQUITY_FACILITY": re.compile(r"\b(?:equity\s+line\s+of\s+credit|committed\s+equity\s+facility)\b", re.IGNORECASE),
}


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript"}:
            self.skip_depth += 1
        elif tag.lower() in {"p", "div", "br", "tr", "li", "td", "th", "section"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript"} and self.skip_depth:
            self.skip_depth -= 1
        elif tag.lower() in {"p", "div", "tr", "li", "td", "th", "section"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip_depth and data:
            self.parts.append(data)


def _visible_text(body: bytes) -> str:
    if not isinstance(body, bytes):
        raise TypeError("SEC filing body must be bytes")
    if len(body) > MAX_FILING_BYTES:
        raise ValueError("SEC filing body exceeds the configured size limit")
    decoded = body.decode("utf-8", errors="replace")
    if "<" not in decoded or ">" not in decoded:
        visible = decoded
    else:
        parser = _VisibleText()
        try:
            parser.feed(decoded)
            parser.close()
        except ValueError as exc:
            raise ValueError("SEC instrument filing HTML parser rejected malformed document") from exc
        visible = "".join(parser.parts)
    return "\n".join(
        text for line in visible.splitlines()
        if (text := re.sub(r"\s+", " ", line).strip())
    )


def extract_sec_instrument_review_leads(
    issuer_id: str, filing: SecFiling, body: bytes, as_of: str,
) -> tuple[SecInstrumentReviewLead, ...]:
    """Extract bounded filing-body review excerpts without asserting instrument terms."""
    if not isinstance(filing, SecFiling):
        raise TypeError("filing must be a validated SecFiling")
    if not isinstance(issuer_id, str) or issuer_id != f"sec-cik-{filing.cik}":
        raise ValueError("issuer ID must match the SEC filing CIK")
    try:
        cutoff = date.fromisoformat(as_of)
        filed_on = date.fromisoformat(filing.filing_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of and filing_date must be canonical ISO dates") from exc
    if cutoff.isoformat() != as_of or filed_on.isoformat() != filing.filing_date:
        raise ValueError("as_of and filing_date must be canonical ISO dates")
    if filed_on > cutoff:
        return ()
    parsed = urlparse(filing.primary_doc_url)
    if parsed.scheme != "https" or parsed.hostname != "www.sec.gov" or not parsed.path.startswith("/Archives/edgar/data/"):
        raise ValueError("instrument evidence requires an official SEC primary filing URL")

    text = _visible_text(body)
    leads = []
    seen = set()
    for line in text.splitlines():
        for instrument_type, pattern in _PATTERNS.items():
            for match in pattern.finditer(line):
                start = max(0, match.start() - 240)
                end = min(len(line), match.end() + 360)
                excerpt = line[start:end].strip()
                key = (instrument_type, excerpt.casefold())
                if key in seen:
                    continue
                seen.add(key)
                leads.append(SecInstrumentReviewLead(
                    issuer_id=issuer_id,
                    instrument_type=instrument_type,
                    filing_form=filing.form,
                    filing_date=filing.filing_date,
                    accession_number=filing.accession_number,
                    source_url=filing.primary_doc_url,
                    excerpt=excerpt[:650],
                ))
                if len(leads) >= 12:
                    return tuple(leads)
    return tuple(leads)
