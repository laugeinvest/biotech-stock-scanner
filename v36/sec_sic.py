"""Conservative SEC SIC classification; candidate flags are not definitive biotech labels."""
from __future__ import annotations
from dataclasses import dataclass

# SIC codes that can identify biotechnology/pharmaceutical research/manufacturing
# candidates. Classification is a review signal, not an investment recommendation.
BIOTECH_SIC_CANDIDATES = {"2833","2834","2835","2836","8731"}


@dataclass(frozen=True)
class IndustryClassification:
    sic: str | None
    sic_description: str | None
    biotech_candidate: bool
    confidence: str
    reason: str


def classify_sec_sic(sic: str | int | None, description: str | None = None) -> IndustryClassification:
    normalized=str(sic).strip().zfill(4) if sic is not None and str(sic).strip().isdigit() else None
    if normalized in BIOTECH_SIC_CANDIDATES:
        return IndustryClassification(normalized,description,True,"CANDIDATE",
            "SEC SIC is in a pharmaceutical, biological research or related candidate group; manual validation required")
    if normalized is None:
        return IndustryClassification(None,description,False,"UNKNOWN","SEC SIC missing or invalid")
    return IndustryClassification(normalized,description,False,"NOT_FLAGGED",
        "SEC SIC is outside the initial biotech candidate allowlist; this does not prove the issuer is not biotech")
