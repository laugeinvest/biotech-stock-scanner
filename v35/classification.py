"""Conservative source-backed sector candidate classification.

SEC SIC is a screening signal, not proof that an issuer is a biotechnology
company. Keep adjacent medical-device issuers separate from biotech candidates.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SectorClassification:
    category: str
    sic_code: str | None
    sic_description: str | None
    rationale: str
    requires_review: bool = True


# SIC descriptions are the SEC's broad industrial classifications.
_BIOPHARMA_CANDIDATES = {
    "2833": "Medicinal chemicals and botanical products",
    "2834": "Pharmaceutical preparations",
    "2835": "In vitro and in vivo diagnostic substances",
    "2836": "Biological products, except diagnostic substances",
}
_RESEARCH_CANDIDATES = {
    "8731": "Commercial physical and biological research",
}
_ADJACENT = {
    "3841": "Surgical and medical instruments and apparatus",
    "3845": "Electromedical and electrotherapeutic apparatus",
    "3846": "Analytical, optical, measuring and control instruments",
}


def classify_sec_sic(sic_code: str | int | None,
                     sic_description: str | None = None) -> SectorClassification:
    """Map SEC SIC to a cautious screening bucket; never assert definitive biotech."""
    code = str(sic_code).strip().zfill(4) if sic_code is not None else ""
    description = (sic_description or "").strip() or None
    if code in _BIOPHARMA_CANDIDATES:
        return SectorClassification(
            "BIOPHARMA_CANDIDATE", code,
            description or _BIOPHARMA_CANDIDATES[code],
            "SEC SIC indicates pharmaceutical/biological products; verify pipeline and business model.",
        )
    if code in _RESEARCH_CANDIDATES:
        return SectorClassification(
            "BIO_RESEARCH_CANDIDATE", code,
            description or _RESEARCH_CANDIDATES[code],
            "SEC SIC indicates biological/physical research; verify that issuer is a product-focused biotech.",
        )
    if code in _ADJACENT:
        return SectorClassification(
            "MEDTECH_ADJACENT", code,
            description or _ADJACENT[code],
            "Medical-device/instrument SIC; retain as adjacent, not core biotech.",
        )
    return SectorClassification(
        "UNCLASSIFIED", code or None, description,
        "No supported biotech-sector inference from this SIC code.",
    )
