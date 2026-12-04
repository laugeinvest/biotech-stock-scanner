"""Unified issuer research profile and evidence-gated readiness scoring."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from v36.classification import ClassificationResult, SectorSignal, classify_issuer
from v36.trials import IssuerTrialProfile, TrialLinkCandidate, TrialSponsorRecord, link_trial_sponsors


@dataclass(frozen=True)
class EvidenceItem:
    field: str
    source_name: str
    source_url: str
    independent_source: str
    detail: str
    verified: bool = False

    def valid(self) -> bool:
        return bool(
            self.field.strip()
            and self.source_name.strip()
            and self.source_url.startswith("https://")
            and self.independent_source.strip()
            and self.detail.strip()
        )


@dataclass(frozen=True)
class IssuerResearchProfile:
    issuer_id: str
    legal_name: str
    classification: ClassificationResult
    trial_candidates: tuple[TrialLinkCandidate, ...]
    evidence: tuple[EvidenceItem, ...]
    coverage: float
    evidence_confidence: float
    research_readiness: str
    warnings: tuple[str, ...]


def build_issuer_profile(
    issuer: IssuerTrialProfile,
    sector_signals: Iterable[SectorSignal],
    trials: Iterable[TrialSponsorRecord],
    evidence: Iterable[EvidenceItem] = (),
) -> IssuerResearchProfile:
    """Combine source-backed classification, trial candidates and coverage.

    Coverage measures presence of evidence categories, not company quality.
    No clinical trial is counted as a verified asset from sponsor-name matching.
    """
    classification = classify_issuer(sector_signals)
    trial_links = tuple(link_trial_sponsors([issuer], trials))
    evidence_items = tuple(evidence)
    valid_evidence = tuple(item for item in evidence_items if item.valid())
    invalid_count = sum(1 for item in evidence_items if not item.valid())

    fields = {item.field for item in valid_evidence}
    expected = {"identity", "sector", "clinical", "financial", "dilution"}
    covered = len(fields & expected)
    coverage = covered / len(expected)

    verified = [item for item in valid_evidence if item.verified]
    confidence = len(verified) / len(valid_evidence) if valid_evidence else 0.0

    warnings: list[str] = []
    if classification.category not in {"BIOTECH_CANDIDATE"}:
        warnings.append("SECTOR_NOT_CONFIRMED_AS_BIOTECH_CANDIDATE")
    if any(link.match_status in {"NAME_MATCH_REVIEW", "AMBIGUOUS"} for link in trial_links):
        warnings.append("CLINICAL_SPONSOR_MATCH_REQUIRES_MANUAL_REVIEW")
    if any(link.match_status == "NO_MATCH" for link in trial_links):
        warnings.append("UNMATCHED_TRIAL_SPONSORS_PRESENT")
    if invalid_count:
        warnings.append("INVALID_EVIDENCE_RECORDS_REJECTED")
    if "financial" not in fields:
        warnings.append("FINANCIAL_EVIDENCE_MISSING")
    if "dilution" not in fields:
        warnings.append("DILUTION_EVIDENCE_MISSING")
    if coverage < 0.8:
        warnings.append("LOW_RESEARCH_COVERAGE")
    if confidence < 0.5:
        warnings.append("LOW_VERIFIED_EVIDENCE_CONFIDENCE")

    if classification.category != "BIOTECH_CANDIDATE":
        readiness = "SCREENING_ONLY"
    elif coverage >= 0.8 and confidence >= 0.5 and not invalid_count:
        readiness = "RESEARCH_READY"
    else:
        readiness = "INCOMPLETE_REQUIRES_RESEARCH"

    return IssuerResearchProfile(
        issuer_id=issuer.issuer_id,
        legal_name=issuer.legal_name,
        classification=classification,
        trial_candidates=trial_links,
        evidence=valid_evidence,
        coverage=coverage,
        evidence_confidence=confidence,
        research_readiness=readiness,
        warnings=tuple(dict.fromkeys(warnings)),
    )
