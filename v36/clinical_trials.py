"""Normalize ClinicalTrials.gov study records and flag sponsor-identity leads.

Sponsor-name similarity is never treated as proof of legal sponsorship. The module
only emits reviewable links between a canonical issuer and a registry study.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from difflib import SequenceMatcher
from .issuers import Issuer

@dataclass(frozen=True)
class ClinicalStudyLead:
    nct_id: str
    title: str
    sponsor_name: str | None
    phase: tuple[str,...]
    overall_status: str | None
    start_date: str | None
    primary_completion_date: str | None
    conditions: tuple[str,...]
    interventions: tuple[str,...]
    source_url: str
    retrieved_at: datetime

@dataclass(frozen=True)
class SponsorMatch:
    issuer_id: str
    nct_id: str
    status: str
    similarity: float
    warning: str

def normalize_clinical_study(study: dict, retrieved_at: datetime | None = None) -> ClinicalStudyLead:
    if not isinstance(study,dict):
        raise ValueError("ClinicalTrials.gov study must be an object")
    protocol=study.get("protocolSection") or {}
    ident=protocol.get("identificationModule") or {}
    design=protocol.get("designModule") or {}
    status=protocol.get("statusModule") or {}
    sponsor=((ident.get("organization") or {}).get("fullName")
             or (ident.get("organization") or {}).get("name"))
    nct=ident.get("nctId")
    if not isinstance(nct,str) or not re.fullmatch(r"NCT\d{8}",nct):
        raise ValueError("ClinicalTrials.gov record requires a valid NCT identifier")
    if not isinstance(ident.get("briefTitle"),str) or not ident["briefTitle"].strip():
        raise ValueError("ClinicalTrials.gov record requires a brief title")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    conditions=(protocol.get("conditionsModule") or {}).get("conditions") or []
    interventions=(protocol.get("armsInterventionsModule") or {}).get("interventions") or []
    if not isinstance(conditions,list) or not isinstance(interventions,list):
        raise ValueError("ClinicalTrials.gov conditions and interventions must be lists")
    if not isinstance(design.get("phases") or [],list):
        raise ValueError("ClinicalTrials.gov phases must be a list")
    return ClinicalStudyLead(
        nct_id=nct,
        title=ident["briefTitle"].strip(),
        sponsor_name=str(sponsor).strip() if sponsor else None,
        phase=tuple(design.get("phases") or []),
        overall_status=status.get("overallStatus"),
        start_date=((status.get("startDateStruct") or {}).get("date")),
        primary_completion_date=((status.get("primaryCompletionDateStruct") or {}).get("date")),
        conditions=tuple(str(x) for x in conditions if x),
        interventions=tuple(str((x or {}).get("name") or "") for x in interventions if (x or {}).get("name")),
        source_url=f"https://clinicaltrials.gov/study/{nct}",
        retrieved_at=retrieved_at,
    )

def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]","",(value or "").casefold())

def match_trial_sponsor(issuer: Issuer, study: ClinicalStudyLead) -> SponsorMatch:
    sponsor=study.sponsor_name or ""
    left,right=_norm(issuer.legal_name),_norm(sponsor)
    if not left or not right:
        return SponsorMatch(issuer.issuer_id,study.nct_id,"UNKNOWN",0.0,
            "Sponsor identity is missing; do not attribute this trial to the issuer")
    similarity=SequenceMatcher(None,left,right).ratio()
    if left==right:
        status="EXACT_NAME_REVIEW"
        warning="Exact normalized name only; legal-entity and subsidiary relationship still require verification"
    elif len(left)>=8 and (left in right or right in left):
        status="STRONG_OVERLAP_REVIEW"
        warning="Sponsor name overlaps issuer name; verify subsidiary, CRO and collaborator relationships"
    elif similarity>=0.92:
        status="FUZZY_REVIEW"
        warning="Fuzzy sponsor-name similarity is a lead only, not a confirmed issuer relationship"
    else:
        status="NO_MATCH"
        warning="No conservative sponsor-name match"
    return SponsorMatch(issuer.issuer_id,study.nct_id,status,round(similarity,4),warning)
