"""Conservative structured clues for financing terms in SEC filing text.

Amounts and lifecycle phrases are evidence snippets only. They are never treated
as verified available capacity or an active instrument without exhibit review.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import re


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
class FinancingTermClue:
    category: str
    anchor: str
    amount_text: str | None
    lifecycle_clues: tuple[str, ...]
    excerpt: str
    status: str = "REQUIRES_PRIMARY_EXHIBIT_AND_SUBSEQUENT_FILING_REVIEW"


_ANCHORS = {
    "ATM": r"at.the.market(?: offering)?|ATM Agreement|sales agreement",
    "WARRANT": r"(?:pre.funded |common stock )warrants?|warrant exercise",
    "CONVERTIBLE": r"convertible notes?|convertible debentures?|convertible preferred",
    "EQUITY_FACILITY": r"equity line of credit|standby equity purchase agreement|committed equity facility",
    "OFFERING": r"registered direct offering|underwritten public offering|private placement",
}
_AMOUNT = re.compile(
    r"(?<![A-Za-z])(?:US\s*)?\$\s*\d[\d,]*(?:\.\d+)?\s*"
    r"(?:billion|million|thousand|bn|mm|m|k)?",
    re.IGNORECASE,
)
_LIFECYCLE = re.compile(
    r"terminated|termination|expired|expiration|suspended|resumed|"
    r"remaining for future offerings|available for future sales|"
    r"entered into|effective as of|amended and restated",
    re.IGNORECASE,
)


def _text(source: str) -> str:
    parser = _VisibleText()
    parser.feed(source)
    return re.sub(r"\s+", " ", " ".join(parser.parts))


def extract_financing_term_clues(
    source: str, *, window_chars: int = 1800, max_per_category: int = 8
) -> tuple[FinancingTermClue, ...]:
    """Extract nearby amount/lifecycle phrases, retaining review-only status."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be non-empty filing HTML or text")
    if window_chars < 100 or max_per_category < 1:
        raise ValueError("window_chars must be >= 100 and max_per_category >= 1")
    text = _text(source)
    output: list[FinancingTermClue] = []
    for category, pattern in _ANCHORS.items():
        seen: set[tuple[str, tuple[str, ...]]] = set()
        count = 0
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            start = max(0, match.start() - window_chars // 2)
            end = min(len(text), match.end() + window_chars // 2)
            excerpt = text[start:end]
            amounts = _AMOUNT.findall(excerpt)
            lifecycle = tuple(dict.fromkeys(
                m.group(0).lower() for m in _LIFECYCLE.finditer(excerpt)
            ))
            # Emit one clue per unique amount/lifecycle combination in this category.
            amount = amounts[0].strip() if amounts else None
            signature = (amount or "", lifecycle)
            if signature in seen:
                continue
            seen.add(signature)
            output.append(FinancingTermClue(
                category=category,
                anchor=match.group(0),
                amount_text=amount,
                lifecycle_clues=lifecycle,
                excerpt=excerpt,
            ))
            count += 1
            if count >= max_per_category:
                break
    return tuple(output)
