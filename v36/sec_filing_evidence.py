"""Conservative evidence extraction from official SEC primary filing bodies.

This module emits review evidence, never a definitive biotech classification. It requires
both development/pipeline language and a therapeutic modality or treatment context.
"""
from __future__ import annotations

from datetime import date
from html.parser import HTMLParser
import re

from .biotech_candidates import BiotechEvidence
from .sec_submissions import SecFiling

MAX_FILING_BYTES = 10 * 1024 * 1024
_PIPELINE = re.compile(
    r"\b(?:pipeline|investigational|preclinical|clinical[- ]stage|"
    r"phase\s+(?:i|ii|iii|1|2|3)(?:\s*/\s*(?:i|ii|iii|1|2|3))?|"
    r"product candidate|drug candidate|therapeutic candidate|"
    r"lead candidate|development candidate)\b",
    re.IGNORECASE,
)
_THERAPEUTIC = re.compile(
    r"\b(?:drug|therapeutic|therapy|treatment|biologic|antibody|"
    r"vaccine|gene therapy|cell therapy|small molecule|medical device|"
    r"modality|indication)\b",
    re.IGNORECASE,
)
_SKIP_TAGS = {"script", "style", "noscript"}


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in _SKIP_TAGS:
            self._skip += 1
        elif tag.lower() in {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "section", "article"}:
            self.parts.append("\n")
        elif tag.lower() in {"td", "th"}:
            # SEC filing tables often place unrelated phrases in adjacent cells.
            # Separate cells so text cannot accidentally satisfy both evidence
            # predicates merely because HTML markup was stripped.
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in _SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag.lower() in {"p", "div", "tr", "li", "section", "article"}:
            self.parts.append("\n")
        elif tag.lower() in {"td", "th"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip and data:
            self.parts.append(data)


def _filing_text(body: bytes) -> str:
    if not isinstance(body, bytes):
        raise TypeError("SEC filing body must be bytes")
    if not body:
        return ""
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
            raise ValueError("SEC filing HTML parser rejected malformed document") from exc
        visible = "".join(parser.parts)
    return "\n".join(
        normalized for line in visible.splitlines()
        if (normalized := re.sub(r"\s+", " ", line).strip())
    )


def extract_pipeline_disclosure_evidence(
    filing: SecFiling, body: bytes, as_of: str
) -> tuple[BiotechEvidence, ...]:
    """Return source-linked review evidence for matched SEC filing passages.

    A passage must contain at least one pipeline/development marker and one
    therapeutic-context marker. Only filings published on or before as_of are
    eligible; future-dated filings return no evidence.
    """
    if not isinstance(filing, SecFiling):
        raise TypeError("filing must be a validated SecFiling")
    try:
        if not isinstance(as_of, str) or date.fromisoformat(as_of).isoformat() != as_of:
            raise ValueError
        parsed_as_of = date.fromisoformat(as_of)
    except ValueError as exc:
        raise ValueError("as_of must be a canonical ISO date") from exc
    try:
        if (
            not isinstance(filing.filing_date, str)
            or date.fromisoformat(filing.filing_date).isoformat() != filing.filing_date
        ):
            raise ValueError
        filed_on = date.fromisoformat(filing.filing_date)
    except ValueError as exc:
        raise ValueError("SEC filing_date must be a canonical ISO date") from exc
    if filed_on > parsed_as_of:
        return ()

    text = _filing_text(body)
    if not text:
        return ()
    evidence = []
    seen = set()
    for paragraph in text.splitlines():
        for match in _PIPELINE.finditer(paragraph):
            start = max(0, match.start() - 280)
            end = min(len(paragraph), match.end() + 420)
            excerpt = paragraph[start:end].strip()
            if not _THERAPEUTIC.search(excerpt):
                continue
            key = excerpt.casefold()
            if key in seen:
                continue
            seen.add(key)
            evidence.append(BiotechEvidence(
                issuer_id=f"sec-cik-{filing.cik}",
                evidence_type="PIPELINE_DISCLOSURE",
                source_url=filing.primary_doc_url,
                observed_on=as_of,
                verified=True,
                detail=excerpt[:700],
            ))
            if len(evidence) >= 20:
                break
        if len(evidence) >= 20:
            break
    return tuple(evidence)
