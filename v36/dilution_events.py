"""Flag financing-related language in SEC filings for human review.

This is a candidate finder only. It does not extract security terms, share counts,
pricing, exercise status or legal conclusions from narrative text.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import re


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style"}:
            self._hidden += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style"} and self._hidden:
            self._hidden -= 1

    def handle_data(self, data):
        if not self._hidden and data.strip():
            self.parts.append(data.strip())


@dataclass(frozen=True)
class FinancingLanguageCandidate:
    category: str
    matched_term: str
    excerpt: str
    review_required: bool = True
    status: str = "FILING_LANGUAGE_CANDIDATE_NOT_VERIFIED_INSTRUMENT"


_PATTERNS = {
    "ATM_OR_EQUITY_DISTRIBUTION": (
        r"at.the.market offering", r"at.the.market sales agreement",
        r"equity distribution agreement", r"sales agent agreement",
    ),
    "REGISTERED_OFFERING": (
        r"registered direct offering", r"underwritten public offering",
        r"public offering of (?:common stock|shares)", r"private placement",
    ),
    "WARRANTS": (
        r"common stock warrants?", r"pre.funded warrants?", r"warrant inducement",
        r"warrant exercise",
    ),
    "CONVERTIBLE_SECURITIES": (
        r"convertible notes?", r"convertible debentures?", r"convertible preferred",
        r"notes? convertible into (?:shares|common stock)",
    ),
    "EQUITY_LINE_OR_COMMITMENT": (
        r"equity line of credit", r"committed equity facility",
        r"purchase agreement.*(?:shares|common stock)",
    ),
    "REVERSE_OR_FORWARD_SPLIT": (
        r"reverse stock split", r"reverse split", r"forward stock split",
    ),
}


def _plain_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts))


def find_financing_language_candidates(
    html: str, *, max_per_category: int = 5, context_chars: int = 180
) -> tuple[FinancingLanguageCandidate, ...]:
    """Return bounded excerpts around financing-related terms for review."""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("filing HTML must be a non-empty string")
    if max_per_category < 1 or context_chars < 30:
        raise ValueError("max_per_category and context_chars must be positive")
    text = _plain_text(html)
    results: list[FinancingLanguageCandidate] = []
    for category, patterns in _PATTERNS.items():
        found = 0
        for pattern in patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                start = max(0, match.start() - context_chars)
                end = min(len(text), match.end() + context_chars)
                results.append(FinancingLanguageCandidate(
                    category=category,
                    matched_term=match.group(0),
                    excerpt=text[start:end],
                ))
                found += 1
                if found >= max_per_category:
                    break
            if found >= max_per_category:
                break
    return tuple(results)
