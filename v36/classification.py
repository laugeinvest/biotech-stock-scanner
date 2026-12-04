"""Conservative, source-neutral biotech classification for V36.

This module deliberately separates a screening candidate from a verified biotech
issuer. It does not infer sector from ticker symbols, company names alone, or a
single broad industry code.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


DIRECT_SIGNALS = {
    "clinical_pipeline",
    "biologic_or_drug_product",
    "biotech_regulatory_filing",
}
INDIRECT_SIGNALS = {
    "biopharma_industry_code",
    "biological_research_industry_code",
    "biotech_business_description",
}
ADJACENT_SIGNALS = {
    "medical_device_industry_code",
    "medtech_business_description",
}
ALL_SIGNAL_KINDS = DIRECT_SIGNALS | INDIRECT_SIGNALS | ADJACENT_SIGNALS | {
    "primary_business_outside_biotech",
}


@dataclass(frozen=True)
class SectorSignal:
    kind: str
    source_name: str
    source_url: str
    independent_source: str
    detail: str

    def validate(self) -> None:
        if self.kind not in ALL_SIGNAL_KINDS:
            raise ValueError(f"unsupported sector signal kind: {self.kind}")
        if not self.source_name.strip():
            raise ValueError("source_name is required")
        if not self.source_url.startswith("https://"):
            raise ValueError("source_url must use HTTPS")
        if not self.independent_source.strip():
            raise ValueError("independent_source is required")
        if not self.detail.strip():
            raise ValueError("detail is required")


@dataclass(frozen=True)
class ClassificationResult:
    category: str
    confidence_band: str
    rationale: str
    accepted_signals: tuple[SectorSignal, ...]
    rejected_signals: tuple[tuple[SectorSignal, str], ...]

    @property
    def requires_human_review(self) -> bool:
        return self.category != "UNCLASSIFIED" and self.category != "OUT_OF_SCOPE"


def classify_issuer(signals: Iterable[SectorSignal]) -> ClassificationResult:
    """Classify an issuer using independent evidence, never ticker/name heuristics.

    A single direct pipeline/product signal yields a candidate, not verification.
    Two distinct direct evidence sources yield a stronger candidate. Indirect
    industry-code/description evidence requires two independent sources. Medtech
    is kept separate from core biotech. A declared non-biotech primary business
    forces manual review rather than silently overriding contradictory evidence.
    """
    accepted: list[SectorSignal] = []
    rejected: list[tuple[SectorSignal, str]] = []
    seen: set[tuple[str, str]] = set()
    for signal in signals:
        try:
            signal.validate()
        except (AttributeError, TypeError, ValueError) as exc:
            rejected.append((signal, str(exc)))
            continue
        key = (signal.kind, signal.independent_source.casefold())
        if key in seen:
            rejected.append((signal, "duplicate signal from the same independent source"))
            continue
        seen.add(key)
        accepted.append(signal)

    kinds = {s.kind for s in accepted}
    direct = [s for s in accepted if s.kind in DIRECT_SIGNALS]
    indirect = [s for s in accepted if s.kind in INDIRECT_SIGNALS]
    adjacent = [s for s in accepted if s.kind in ADJACENT_SIGNALS]

    if "primary_business_outside_biotech" in kinds:
        return ClassificationResult(
            "REVIEW_CONFLICT", "LOW",
            "A source describes the primary business as outside biotech; resolve against any positive pipeline evidence.",
            tuple(accepted), tuple(rejected),
        )
    if direct:
        independent_direct = {s.independent_source.casefold() for s in direct}
        band = "MEDIUM" if len(independent_direct) == 1 else "HIGH"
        return ClassificationResult(
            "BIOTECH_CANDIDATE", band,
            "Direct product, pipeline, or biotech regulatory evidence exists; candidate status is not a final sector verification.",
            tuple(accepted), tuple(rejected),
        )
    independent_indirect = {s.independent_source.casefold() for s in indirect}
    if len(independent_indirect) >= 2:
        return ClassificationResult(
            "BIOTECH_CANDIDATE", "MEDIUM",
            "At least two independent indirect industry/business signals support biotech screening; verify products and pipeline.",
            tuple(accepted), tuple(rejected),
        )
    if adjacent:
        return ClassificationResult(
            "MEDTECH_ADJACENT", "LOW",
            "Only medical-device or adjacent medtech evidence was found; do not include as core biotech by default.",
            tuple(accepted), tuple(rejected),
        )
    if indirect:
        return ClassificationResult(
            "REVIEW", "LOW",
            "Only one indirect industry/business signal exists; more independent evidence is required.",
            tuple(accepted), tuple(rejected),
        )
    return ClassificationResult(
        "UNCLASSIFIED", "NONE",
        "No supported biotech or adjacent-sector evidence was supplied.",
        tuple(accepted), tuple(rejected),
    )
