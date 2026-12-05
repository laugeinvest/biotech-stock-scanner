"""Candidate finder for warrant-related events in SEC filing text.

Every candidate requires exhibit-level review. Counts are not automatically
applied to a warrant rollforward because narrative language may describe
historical, proposed, maximum or post-split quantities.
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
class WarrantEventCandidate:
    event_type: str
    matched_phrase: str
    quantity_text: str | None
    quantity_context: str | None
    excerpt: str
    source_url: str
    polarity: str = "UNCERTAIN"
    status: str = "CANDIDATE_REQUIRES_PRIMARY_EXHIBIT_REVIEW"


_EVENT_PATTERNS = {
    "EXERCISED": r"warrants?\s+(?:were\s+)?exercised|exercised.{0,100}?warrants?|exercise of (?:the )?warrants?|warrant exercise",
    "ISSUED": r"(?:issued|issuance of|granted)\s+(?:new )?(?:\d[\d,]*\s+)?(?:common stock )?warrants?|warrants?\s+(?:were\s+)?issued",
    "EXPIRED": r"warrants?\s+(?:have\s+)?expired|expiration of (?:the )?warrants?",
    "CANCELLED": r"warrants?\s+(?:were\s+)?(?:cancelled|canceled|terminated)|cancellation of (?:the )?warrants?",
    "CONVERTED": r"warrants?\s+(?:were\s+)?converted|conversion of (?:the )?warrants?",
}
_QUANTITY = re.compile(
    r"(?P<quantity>\d[\d,]*)\s+(?:shares?|warrants?)"
    r"|(?:exercise|issuance|conversion) of\s+(?P<quantity2>\d[\d,]*)\s+warrants?",
    re.I,
)
_NEGATED = re.compile(r"\b(?:no|not|neither|none|did not|were not|was not|without)\b", re.I)
_HYPOTHETICAL = re.compile(r"\b(?:if|when|could|would|may|might|potential|expected to|subject to)\b", re.I)


def _polarity(excerpt: str, match_start: int) -> str:
    preceding = excerpt[max(0, match_start - 110):match_start]
    following = excerpt[match_start:match_start + 100]
    if _NEGATED.search(preceding) or re.search(r"\b(?:no|not|neither)\b", following, re.I):
        return "NEGATED"
    if _HYPOTHETICAL.search(preceding):
        return "HYPOTHETICAL"
    return "AFFIRMED_OR_UNCLEAR"


def find_warrant_event_candidates(
    source: str,
    *,
    source_url: str,
    context_chars: int = 260,
    max_per_type: int = 12,
) -> tuple[WarrantEventCandidate, ...]:
    """Return bounded event excerpts with nearby explicit warrant quantities."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be non-empty filing HTML or text")
    if context_chars < 80 or max_per_type < 1:
        raise ValueError("context_chars must be >= 80 and max_per_type >= 1")
    parsed = urlsplit(source_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("source_url must be an HTTPS URL with a hostname")
    parser = _VisibleText()
    parser.feed(source)
    text = re.sub(r"\s+", " ", " ".join(parser.parts))
    results: list[WarrantEventCandidate] = []
    for event_type, pattern in _EVENT_PATTERNS.items():
        seen: set[tuple[str, str | None]] = set()
        count = 0
        for match in re.finditer(pattern, text, flags=re.I):
            start = max(0, match.start() - context_chars // 2)
            end = min(len(text), match.end() + context_chars // 2)
            excerpt = text[start:end]
            quantity_match = _QUANTITY.search(excerpt)
            quantity_text = None
            quantity_context = None
            if quantity_match:
                quantity_text = (quantity_match.group("quantity") or quantity_match.group("quantity2"))
                quantity_context = quantity_match.group(0)
            key = (excerpt.casefold(), quantity_text)
            if key in seen:
                continue
            seen.add(key)
            results.append(WarrantEventCandidate(
                event_type=event_type,
                matched_phrase=match.group(0),
                quantity_text=quantity_text,
                quantity_context=quantity_context,
                excerpt=excerpt,
                source_url=source_url,
                polarity=_polarity(excerpt, match.start() - start),
            ))
            count += 1
            if count >= max_per_type:
                break
    return tuple(results)
