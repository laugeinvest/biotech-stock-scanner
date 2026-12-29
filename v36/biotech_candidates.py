"""Evidence-based biotech candidate triage; never emits a definitive biotech label."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from typing import Literal
from urllib.parse import urlparse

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
        if not isinstance(self.evidence_type, str) or self.evidence_type not in {
            "INDUSTRY_CLASSIFICATION","OFFICIAL_COMPANY_DESCRIPTION","PIPELINE_DISCLOSURE",
            "CLINICAL_TRIAL","REGULATORY_PRODUCT"}:
            raise ValueError("supported biotech evidence type is required")
        if not isinstance(self.source_url, str):
            raise ValueError("biotech evidence source must be an absolute HTTPS URL")
        parsed_url = urlparse(self.source_url)
        if (
            parsed_url.scheme != "https"
            or not parsed_url.hostname
            or parsed_url.username is not None
            or parsed_url.password is not None
        ):
            raise ValueError("biotech evidence source must be an absolute HTTPS URL without embedded credentials")
        if not isinstance(self.observed_on,str):
            raise ValueError("observed_on must be an ISO date string")
        try:
            parsed_observed = date.fromisoformat(self.observed_on)
        except ValueError as exc:
            raise ValueError("observed_on must be an ISO date") from exc
        if parsed_observed.isoformat() != self.observed_on:
            raise ValueError("observed_on must use canonical YYYY-MM-DD format")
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

    def __post_init__(self):
        if not isinstance(self.issuer_id, str) or not self.issuer_id.strip():
            raise ValueError("assessment issuer ID is required")
        if not isinstance(self.triage_status, str) or self.triage_status not in {"HIGH_REVIEW_PRIORITY", "REVIEW", "UNVERIFIED_LEAD", "UNKNOWN"}:
            raise ValueError("invalid biotech triage status")
        if not isinstance(self.verified_evidence_types, tuple) or any(
            item not in {"INDUSTRY_CLASSIFICATION", "OFFICIAL_COMPANY_DESCRIPTION",
                         "PIPELINE_DISCLOSURE", "CLINICAL_TRIAL", "REGULATORY_PRODUCT"}
            for item in self.verified_evidence_types
        ):
            raise TypeError("verified evidence types must be a tuple of supported values")
        for value in (self.unverified_evidence_count, self.independent_verified_sources):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError("biotech assessment counts must be non-negative integers")
        if not isinstance(self.source_urls, tuple) or any(
            not isinstance(url, str) or not url.startswith("https://")
            for url in self.source_urls
        ):
            raise TypeError("assessment source URLs must be a tuple of HTTPS strings")
        if len(self.verified_evidence_types) != len(set(self.verified_evidence_types)):
            raise ValueError("verified evidence types must be unique")
        if len(self.source_urls) != len(set(self.source_urls)):
            raise ValueError("assessment source URLs must be unique")
        if self.independent_verified_sources > len(self.source_urls):
            raise ValueError("independent source count cannot exceed source URL count")
        if not isinstance(self.warning, str) or not self.warning.strip():
            raise ValueError("biotech assessment warning is required")


def assess_biotech_candidate(issuer_id: str, evidence: tuple[BiotechEvidence,...]) -> BiotechCandidateAssessment:
    if not isinstance(issuer_id, str) or not issuer_id.strip():
        raise ValueError("issuer ID is required")
    if not isinstance(evidence, (tuple, list)):
        raise TypeError("biotech evidence must be a tuple or list")
    if any(not isinstance(item, BiotechEvidence) for item in evidence):
        raise TypeError("biotech evidence must contain BiotechEvidence records")
    relevant=[item for item in evidence if item.issuer_id==issuer_id]
    verified_types=tuple(sorted({item.evidence_type for item in relevant if item.verified}))
    unverified=sum(1 for item in relevant if not item.verified)
    urls=tuple(dict.fromkeys(item.source_url for item in relevant))
    # SEC endpoints use multiple subdomains (data.sec.gov, www.sec.gov), but
    # they are one regulator/source authority. Do not inflate independent-source
    # counts by treating hostnames under the same SEC registrable domain as
    # independent evidence providers.
    def source_authority(url: str) -> str:
        hostname = (urlparse(url).hostname or "").casefold().rstrip(".")
        if hostname == "sec.gov" or hostname.endswith(".sec.gov"):
            return "sec.gov"
        if hostname.startswith("www."):
            return hostname[4:]
        return hostname

    independent_sources=len({
        source_authority(item.source_url) for item in relevant if item.verified
    })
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
