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
    last_update_submitted: str | None = None
    study_first_submitted: str | None = None

    def __post_init__(self):
        if not isinstance(self.nct_id, str) or not re.fullmatch(r"NCT\d{8}", self.nct_id):
            raise ValueError("clinical study requires a valid NCT identifier")
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("clinical study title is required")
        for name, value in (
            ("sponsor_name", self.sponsor_name),
            ("overall_status", self.overall_status),
            ("start_date", self.start_date),
            ("primary_completion_date", self.primary_completion_date),
            ("last_update_submitted", self.last_update_submitted),
            ("study_first_submitted", self.study_first_submitted),
        ):
            if value is not None and not isinstance(value, str):
                raise ValueError(f"clinical study {name} must be a string or None")
        if not isinstance(self.source_url, str) or self.source_url != f"https://clinicaltrials.gov/study/{self.nct_id}":
            raise ValueError("clinical study source URL must match its NCT identifier")
        if not isinstance(self.retrieved_at, datetime) or self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("clinical study retrieved_at must be timezone-aware")
        for name, values in (("phase", self.phase), ("conditions", self.conditions),
                             ("interventions", self.interventions)):
            if not isinstance(values, tuple) or any(not isinstance(item, str) for item in values):
                raise ValueError(f"clinical study {name} must be a tuple of strings")


@dataclass(frozen=True)
class SponsorMatch:
    issuer_id: str
    nct_id: str
    status: str
    similarity: float
    warning: str

    def __post_init__(self):
        if not isinstance(self.issuer_id, str) or not self.issuer_id.strip():
            raise ValueError("sponsor match requires issuer ID")
        if not isinstance(self.nct_id, str) or not re.fullmatch(r"NCT\d{8}", self.nct_id):
            raise ValueError("sponsor match requires a valid NCT identifier")
        if self.status not in {"UNKNOWN", "NO_MATCH", "EXACT_NAME_REVIEW",
                               "STRONG_OVERLAP_REVIEW", "FUZZY_REVIEW",
                               "AMBIGUOUS_ALIAS_REVIEW"}:
            raise ValueError("invalid sponsor match status")
        if (not isinstance(self.similarity, (int, float)) or isinstance(self.similarity, bool)
                or not 0 <= self.similarity <= 1):
            raise ValueError("sponsor match similarity must be in [0,1]")
        if not isinstance(self.warning, str) or not self.warning.strip():
            raise ValueError("sponsor match warning is required")

def normalize_clinical_study(study: dict, retrieved_at: datetime | None = None) -> ClinicalStudyLead:
    if not isinstance(study,dict):
        raise ValueError("ClinicalTrials.gov study must be an object")
    protocol=study.get("protocolSection")
    if protocol is not None and not isinstance(protocol, dict):
        raise ValueError("ClinicalTrials.gov protocolSection must be an object")
    protocol=protocol or {}
    ident=protocol.get("identificationModule")
    design=protocol.get("designModule")
    status=protocol.get("statusModule")
    for name, module in (("identificationModule", ident), ("designModule", design), ("statusModule", status)):
        if module is not None and not isinstance(module, dict):
            raise ValueError(f"ClinicalTrials.gov {name} must be an object")
    ident=ident or {}
    design=design or {}
    status=status or {}
    for name, module in (
        ("identificationModule", ident),
        ("designModule", design),
        ("statusModule", status),
    ):
        if not isinstance(module, dict):
            raise ValueError(f"ClinicalTrials.gov {name} must be an object")
    organization=ident.get("organization")
    if organization is not None and not isinstance(organization, dict):
        raise ValueError("ClinicalTrials.gov sponsor organization must be an object")
    organization=organization or {}
    sponsor=organization.get("fullName") or organization.get("name")
    if sponsor is not None and (not isinstance(sponsor, str) or not sponsor.strip()):
        raise ValueError("ClinicalTrials.gov sponsor name must be a non-empty string when supplied")
    for field in ("overallStatus", "studyLastUpdateSubmitDate"):
        value = status.get(field)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"ClinicalTrials.gov {field} must be a string")
    for field in ("startDateStruct", "primaryCompletionDateStruct", "studyFirstSubmitDateStruct"):
        value = status.get(field)
        if value is not None and not isinstance(value, dict):
            raise ValueError(f"ClinicalTrials.gov {field} must be an object")
        if isinstance(value, dict):
            date_value = value.get("date")
            if date_value is not None and not isinstance(date_value, str):
                raise ValueError(f"ClinicalTrials.gov {field}.date must be a string")
    nct=ident.get("nctId")
    if not isinstance(nct,str) or not re.fullmatch(r"NCT\d{8}",nct):
        raise ValueError("ClinicalTrials.gov record requires a valid NCT identifier")
    if not isinstance(ident.get("briefTitle"),str) or not ident["briefTitle"].strip():
        raise ValueError("ClinicalTrials.gov record requires a brief title")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if not isinstance(retrieved_at, datetime) or retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be a timezone-aware datetime")
    conditions_module=protocol.get("conditionsModule")
    interventions_module=protocol.get("armsInterventionsModule")
    if (conditions_module is not None and not isinstance(conditions_module, dict)) or (
        interventions_module is not None and not isinstance(interventions_module, dict)
    ):
        raise ValueError("ClinicalTrials.gov conditions and interventions modules must be objects")
    conditions_module=conditions_module or {}
    interventions_module=interventions_module or {}
    conditions=conditions_module.get("conditions") or []
    interventions=interventions_module.get("interventions") or []
    phases=design.get("phases") or []
    if not isinstance(conditions,list) or any(not isinstance(item,str) for item in conditions):
        raise ValueError("ClinicalTrials.gov conditions must be a list of strings")
    if not isinstance(interventions,list) or any(
        not isinstance(item,dict) or not isinstance(item.get("name"),str)
        for item in interventions
    ):
        raise ValueError("ClinicalTrials.gov interventions must be a list of named objects")
    if not isinstance(phases,list) or any(not isinstance(item,str) for item in phases):
        raise ValueError("ClinicalTrials.gov phases must be a list of strings")
    return ClinicalStudyLead(
        nct_id=nct,
        title=ident["briefTitle"].strip(),
        sponsor_name=str(sponsor).strip() if sponsor else None,
        phase=tuple(phases),
        overall_status=status.get("overallStatus"),
        start_date=((status.get("startDateStruct") or {}).get("date")),
        primary_completion_date=((status.get("primaryCompletionDateStruct") or {}).get("date")),
        last_update_submitted=status.get("studyLastUpdateSubmitDate"),
        study_first_submitted=((status.get("studyFirstSubmitDateStruct") or {}).get("date")),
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


class ClinicalTrialsClient:
    """Read-only ClinicalTrials.gov API v2 sponsor search with bounded pagination."""
    API_URL="https://clinicaltrials.gov/api/v2/studies"

    def __init__(self,timeout: int=30,opener=None,max_response_bytes: int=25_000_000,
                 max_retries: int=2,base_delay: float=0.5,max_retry_delay: float=8.0,
                 sleeper=None,random_fn=None):
        import random
        import time
        if not isinstance(timeout,int) or isinstance(timeout,bool) or timeout<=0:
            raise ValueError("timeout must be a positive integer")
        if not isinstance(max_response_bytes,int) or isinstance(max_response_bytes,bool) or max_response_bytes<=0:
            raise ValueError("max_response_bytes must be a positive integer")
        if opener is not None and not callable(opener):
            raise TypeError("ClinicalTrials.gov opener must be callable")
        if not isinstance(max_retries,int) or isinstance(max_retries,bool) or not 0<=max_retries<=5:
            raise ValueError("max_retries must be between 0 and 5")
        if (not isinstance(base_delay,(int,float)) or isinstance(base_delay,bool)
                or base_delay<0 or not isinstance(max_retry_delay,(int,float))
                or isinstance(max_retry_delay,bool) or max_retry_delay<base_delay):
            raise ValueError("retry delays must be non-negative and max_retry_delay >= base_delay")
        if sleeper is not None and not callable(sleeper):
            raise TypeError("sleeper must be callable")
        if random_fn is not None and not callable(random_fn):
            raise TypeError("random_fn must be callable")
        self.timeout=timeout
        self.opener=opener
        self.max_response_bytes=max_response_bytes
        self.max_retries=max_retries
        self.base_delay=float(base_delay)
        self.max_retry_delay=float(max_retry_delay)
        self.sleeper=sleeper or time.sleep
        self.random_fn=random_fn or random.random

    def _open_with_retry(self,request,opener):
        from urllib.error import HTTPError, URLError
        import socket
        for attempt in range(self.max_retries+1):
            try:
                return opener(request,timeout=self.timeout)
            except HTTPError as exc:
                retryable=exc.code==429 or 500<=exc.code<=599
                if not retryable or attempt>=self.max_retries:
                    raise
                retry_after=exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay=float(retry_after)
                except (TypeError,ValueError):
                    delay=min(self.max_retry_delay,self.base_delay*(2**attempt))
                    delay*=0.5+max(0.0,min(1.0,float(self.random_fn())))
                self.sleeper(max(0.0,min(self.max_retry_delay,delay)))
            except (URLError,TimeoutError,socket.timeout,ConnectionError):
                if attempt>=self.max_retries:
                    raise
                delay=min(self.max_retry_delay,self.base_delay*(2**attempt))
                delay*=0.5+max(0.0,min(1.0,float(self.random_fn())))
                self.sleeper(max(0.0,min(self.max_retry_delay,delay)))
        raise RuntimeError("ClinicalTrials.gov retry loop exhausted")

    def search_sponsor(self,sponsor_query: str,page_size: int=1000,max_pages: int=20) -> tuple[ClinicalStudyLead,...]:
        import json
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        if not isinstance(sponsor_query,str) or not sponsor_query.strip():
            raise ValueError("sponsor query must be non-empty")
        if not isinstance(page_size,int) or isinstance(page_size,bool) or not 1<=page_size<=1000:
            raise ValueError("page_size must be between 1 and 1000")
        if not isinstance(max_pages,int) or isinstance(max_pages,bool) or max_pages<=0:
            raise ValueError("max_pages must be a positive integer")
        leads=[]
        token=None
        seen_tokens=set()
        opener=self.opener or urlopen
        for _ in range(max_pages):
            params={"query.spons":sponsor_query.strip(),"pageSize":page_size,"format":"json","countTotal":"true"}
            if token:
                params["pageToken"]=token
            request=Request(self.API_URL+"?"+urlencode(params),
                headers={"User-Agent":"V36 biotech scanner; read-only ClinicalTrials.gov client"})
            response=self._open_with_retry(request,opener)
            try:
                payload_bytes=response.read(self.max_response_bytes+1)
            finally:
                close=getattr(response,"close",None)
                if callable(close):
                    close()
            if len(payload_bytes)>self.max_response_bytes:
                raise ValueError("ClinicalTrials.gov response exceeds configured size limit")
            try:
                payload=json.loads(payload_bytes)
            except (UnicodeDecodeError,json.JSONDecodeError) as exc:
                raise ValueError("ClinicalTrials.gov returned invalid JSON") from exc
            if not isinstance(payload,dict) or "studies" not in payload or not isinstance(payload["studies"],list):
                raise ValueError("ClinicalTrials.gov response must contain a studies list")
            if "totalCount" in payload and (
                not isinstance(payload["totalCount"], int)
                or isinstance(payload["totalCount"], bool)
                or payload["totalCount"] < 0
            ):
                raise ValueError("ClinicalTrials.gov totalCount must be a non-negative integer")
            leads.extend(normalize_clinical_study(study) for study in payload["studies"])
            next_token=payload.get("nextPageToken")
            if next_token is not None and (
                not isinstance(next_token, str) or not next_token.strip()
            ):
                raise ValueError("ClinicalTrials.gov nextPageToken must be a non-empty string")
            if not next_token:
                break
            if _ + 1 >= max_pages:
                raise RuntimeError(
                    "ClinicalTrials.gov pagination page limit reached; results may be incomplete"
                )
            if next_token in seen_tokens:
                raise ValueError("ClinicalTrials.gov repeated a pagination token")
            seen_tokens.add(next_token)
            token=next_token
        return tuple(leads)



    def search_issuer(self,issuer: Issuer,page_size: int=1000,max_pages_per_query: int=20,
                      max_queries: int=10):
        """Search legal name and declared aliases, then deduplicate by NCT ID."""
        if not isinstance(issuer, Issuer):
            raise TypeError("issuer must be a canonical Issuer record")
        queries=tuple(dict.fromkeys(name.strip() for name in
            (issuer.legal_name,*issuer.aliases) if isinstance(name,str) and name.strip()))
        if not isinstance(max_queries,int) or isinstance(max_queries,bool) or not 1<=max_queries<=50:
            raise ValueError("max_queries must be between 1 and 50")
        if len(queries)>max_queries:
            raise ValueError("issuer has more legal-name/alias queries than configured maximum")
        studies=[]
        for query in queries:
            studies.extend(self.search_sponsor(query,page_size,max_pages_per_query))
        unique,warnings,conflicted=deduplicate_clinical_studies(tuple(studies))
        return unique,warnings,conflicted


def match_trial_to_issuer_names(issuer: Issuer,study: ClinicalStudyLead) -> SponsorMatch:
    """Compare sponsor with legal name and declared aliases; always a review lead."""
    names=tuple(dict.fromkeys((issuer.legal_name,*issuer.aliases)))
    matches=[]
    for name in names:
        candidate=Issuer(issuer.issuer_id,name,issuer.domicile)
        matches.append(match_trial_sponsor(candidate,study))
    best=max(matches,key=lambda item:item.similarity)
    tied=[item for item in matches if item.similarity==best.similarity]
    if len(tied)>1 and best.similarity>0:
        return SponsorMatch(issuer.issuer_id,study.nct_id,"AMBIGUOUS_ALIAS_REVIEW",
            best.similarity,"Multiple issuer legal-name/alias candidates tie; verify entity relationship")
    return best


def match_trials_to_issuers(studies: tuple[ClinicalStudyLead,...],
                            issuers: tuple[Issuer,...]) -> tuple[SponsorMatch,...]:
    """Return review-only sponsor leads; never auto-confirm subsidiary relationships."""
    results=[]
    for study in studies:
        for issuer in issuers:
            match=match_trial_to_issuer_names(issuer,study)
            if match.status!="NO_MATCH":
                results.append(match)
    return tuple(sorted(results,key=lambda item:(item.issuer_id,item.nct_id)))


def deduplicate_clinical_studies(studies: tuple[ClinicalStudyLead,...]):
    """Deduplicate identical NCT content across fetches; quarantine true conflicts."""
    from dataclasses import replace
    by_id={}
    conflicted=set()
    warnings=[]
    for study in studies:
        if study.nct_id in conflicted:
            continue
        previous=by_id.get(study.nct_id)
        if previous is None:
            by_id[study.nct_id]=study
            continue
        # Alias searches retrieve the same registry record at different moments.
        # Retrieval time is provenance, not study content, and must not create
        # a false conflict.
        comparable=replace(study,retrieved_at=previous.retrieved_at)
        if comparable!=previous:
            by_id.pop(study.nct_id,None)
            conflicted.add(study.nct_id)
            warnings.append(f"Conflicting ClinicalTrials.gov records for {study.nct_id}; quarantined")
    return tuple(by_id[key] for key in sorted(by_id)),tuple(warnings),tuple(sorted(conflicted))
