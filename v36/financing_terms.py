"""Conservative phrase-level financing clues from SEC filing text.

Amounts are emitted only when tied to an explicit financing qualifier in the
same sentence. These remain review clues, never verified remaining capacity.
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
    amount_qualifier: str | None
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
_MONEY = r"\$\s*\d[\d,]*(?:\.\d+)?\s*(?:billion|million|thousand|bn|mm|m|k)"
_AMOUNT_PHRASES = (
    ("remaining for future offerings", re.compile(
        rf"(?:remaining for future offerings(?: of)?\s*(?:approximately\s*)?({_MONEY})|"
        rf"(?:approximately\s*)?({_MONEY})\s+remaining for future offerings)", re.I)),
    ("aggregate offering price", re.compile(
        rf"aggregate offering price(?: of)?\s*(?:up to\s*)?(?:approximately\s*)?({_MONEY})", re.I)),
    ("up to", re.compile(rf"up to\s*(?:approximately\s*)?({_MONEY})", re.I)),
    ("principal amount", re.compile(rf"principal amount(?: of)?\s*({_MONEY})", re.I)),
    ("gross proceeds", re.compile(rf"gross proceeds(?: of)?\s*({_MONEY})", re.I)),
    ("conversion price", re.compile(rf"conversion price(?: of)?\s*({_MONEY})", re.I)),
    ("exercise price", re.compile(rf"exercise price(?: of)?\s*({_MONEY})", re.I)),
)
_LIFECYCLE = re.compile(
    r"terminated|termination|expired|expiration|suspended|resumed|"
    r"remaining for future offerings|available for future sales|"
    r"entered into|effective as of|amended and restated",
    re.I,
)


def _text(source: str) -> str:
    parser = _VisibleText()
    parser.feed(source)
    return re.sub(r"\s+", " ", " ".join(parser.parts))


def _sentences(text: str):
    # Split only at punctuation followed by whitespace and a new sentence
    # starter. This preserves decimal amounts such as $55.9 million.
    for sentence in re.split(r"(?<=[.!?;])\\s+(?=[A-Z])", text):
        sentence = sentence.strip()
        if sentence:
            yield sentence


def extract_financing_term_clues(
    source: str, *, window_chars: int = 1800, max_per_category: int = 8
) -> tuple[FinancingTermClue, ...]:
    """Extract qualified amount phrases and lifecycle clues near financing anchors."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be non-empty filing HTML or text")
    if window_chars < 100 or max_per_category < 1:
        raise ValueError("window_chars must be >= 100 and max_per_category >= 1")
    text = _text(source)
    sentence_list = list(_sentences(text))
    output: list[FinancingTermClue] = []
    for category, pattern in _ANCHORS.items():
        seen: set[tuple[str, str, tuple[str, ...]]] = set()
        count = 0
        for anchor_match in re.finditer(pattern, text, flags=re.I):
            # Prefer the sentence containing the anchor; only use bounded local
            # context if a table/text fragment has no usable sentence boundary.
            sentence_index = next(
                (i for i, item in enumerate(sentence_list)
                 if anchor_match.group(0).lower() in item.lower()),
                None,
            )
            if sentence_index is not None:
                sentence = " ".join(sentence_list[max(0, sentence_index - 1):sentence_index + 2])
            else:
                start = max(0, anchor_match.start() - window_chars // 2)
                end = min(len(text), anchor_match.end() + window_chars // 2)
                sentence = text[start:end]
            amount_text = None
            qualifier = None
            for phrase, amount_pattern in _AMOUNT_PHRASES:
                amount_match = amount_pattern.search(sentence)
                if amount_match:
                    qualifier = phrase
                    amount_text = (amount_match.group(1) or amount_match.group(2)).strip()
                    break
            lifecycle = tuple(dict.fromkeys(
                m.group(0).lower() for m in _LIFECYCLE.finditer(sentence)
            ))
            signature = (amount_text or "", qualifier or "", lifecycle)
            if signature in seen:
                continue
            seen.add(signature)
            output.append(FinancingTermClue(
                category=category,
                anchor=anchor_match.group(0),
                amount_text=amount_text,
                amount_qualifier=qualifier,
                lifecycle_clues=lifecycle,
                excerpt=sentence[:window_chars],
            ))
            count += 1
            if count >= max_per_category:
                break
    return tuple(output)
