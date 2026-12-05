"""Evidence-based biotech candidate triage; never emits a definitive biotech label."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from typing import Literal

EvidenceType=Literal["INDUSTRY_CLASSIFICATION","OFFICIAL_COMPANY_DESCRIPTION","PIPELINE_DISCLOSURE","CLINICAL_TRIAL","REGULATORY_PRODUCT"]

@dataclass(frozen=True)
class BiotechEvidence:
    issuer_id: str
    evidence_type: EvidenceType
    source_url: str
    observed_on: str
    verified: bool
    detail: str

    def __post_init__(self):
        if not isinstance(self.issuer_id,str) or not self.issuer_id.strip():
            raise ValueError("issuer ID is required")
        if self.evidence_type not in {
            "INDUSTRY_CLASSIFICATION","OFFICIAL_COMPANY_DESCRIPTION","PIPELINE_DISCLOSURE",
            "CLINICAL_TRIAL","REGULATORY_PRODUCT"}:
            raise ValueError("supported biotech evidence type is required")
        if not isinstance(self.source_url,str) or not self.source_url.startswith("https://"):
            raise ValueError("biotech evidence source must be HTTPS")
        if not isinstance(self.observed_on,str):
            raise ValueError("observed_on must be an ISO date string")
        try:
            date.fromisoformat(self.observed_on)
        except ValueError as exc:
            raise ValueError("observed_on must be an ISO date") from exc
        if not isinstance(self.verified,bool):
            raise ValueError("biotech evidence verified flag must be a boolean")
        if not isinstance(self.detail,str) or not self.detail.strip():
            raise ValueError("evidence detail is required")

@dataclass(frozen=True)
class BiotechCandidateAssessment:
    issuer_id: str
    triage_status: str
    verified_evidence_types: tuple[str,...]
    unverified_evidence_count: int
    independent_verified_sources: int
    source_urls: tuple[str,...]
    warning: str

def assess_biotech_candidate(issuer_id: str, evidence: tuple[BiotechEvidence,...]) -> BiotechCandidateAssessment:
    relevant=[item for item in evidence if item.issuer_id==issuer_id]
    verified_types=tuple(sorted({item.evidence_type for item in relevant if item.verified}))
    unverified=sum(1 for item in relevant if not item.verified)
    urls=tuple(dict.fromkeys(item.source_url for item in relevant))
    independent_sources=len({item.source_url for item in relevant if item.verified})
    if len(verified_types)>=2 and independent_sources>=2:
        status="HIGH_REVIEW_PRIORITY"
        warning="Multiple verified evidence categories support manual biotech-universe review; this is not a definitive biotech classification"
    elif verified_types:
        status="REVIEW"
        warning="One verified evidence category is insufficient for definitive biotech classification"
    elif relevant:
        status="UNVERIFIED_LEAD"
        warning="Only unverified evidence is present; do not treat as a confirmed biotech candidate"
    else:
        status="UNKNOWN"
        warning="No biotech-specific evidence is available for this issuer"
    return BiotechCandidateAssessment(issuer_id,status,verified_types,unverified,independent_sources,urls,warning)
