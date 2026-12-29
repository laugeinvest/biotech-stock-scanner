"""Vertical SEC biotech enrichment stage: SIC review leads -> companyfacts + filings.

Cash runway is derived only from validated, period-specific SEC XBRL facts. Missing
or insufficient observations remain UNKNOWN; this stage does not score opportunities.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re

from .adapters import AdapterBatch
from .sec_biotech_discovery import discover_sec_biotech_leads
from .sec_cash_runway import CashRunwayAssessment, assess_cash_runway
from .sec_xbrl import SecXbrlFact
from .sec_filing_watchlist import classify_financing_filings

_CIK = re.compile(r"^sec-cik-(\d{10})$")


@dataclass(frozen=True)
class SecIssuerEnrichment:
    issuer_id: str
    triage_status: str
    evidence_urls: tuple[str, ...]
    companyfacts_url: str | None
    companyfacts_count: int | None
    companyfacts_facts: tuple[SecXbrlFact, ...] | None
    cash_runway: CashRunwayAssessment | None
    recent_filings: tuple[dict, ...] | None
    status: str
    warnings: tuple[str, ...]
    verified_evidence_types: tuple[str, ...] = ()
    independent_verified_sources: int = 0
    financing_review_leads: tuple[dict, ...] = ()
    evidence_details: tuple[dict, ...] = ()
    instrument_review_leads: tuple[dict, ...] = ()


@dataclass(frozen=True)
class SecBiotechPipelineResult:
    as_of: str
    status: str
    universe_count: int
    discovery_status: str
    enriched_count: int
    issuers: tuple[SecIssuerEnrichment, ...]
    source_status: dict[str, str]
    warnings: tuple[str, ...]


def run_sec_biotech_enrichment(
    universe: AdapterBatch,
    submissions_client,
    companyfacts_client,
    as_of: str,
    max_issuers: int | None = None,
) -> SecBiotechPipelineResult:
    """Discover evidence-backed leads, enrich SEC facts/filings, and derive runway.

    Network clients are injected so the stage is deterministic in tests. Issuer
    identity is the SEC CIK, never ticker/name. Runway is computed from the actual
    SecXbrlFact observations returned by the SEC companyfacts client.
    """
    parsed = date.fromisoformat(as_of)
    if parsed.isoformat() != as_of:
        raise ValueError("as_of must be a canonical ISO date")
    if not callable(getattr(companyfacts_client, "fetch", None)):
        raise ValueError("companyfacts_client must provide fetch(cik)")

    discovery = discover_sec_biotech_leads(
        universe, submissions_client, as_of, max_issuers=max_issuers
    )
    assessments = {item.issuer_id: item for item in discovery.assessments}
    # Discovery already fetched and validated each SEC submissions record. Reuse it
    # here instead of issuing a second request for the same CIK in this scan.
    submissions_by_issuer = dict(discovery.submissions_by_issuer)
    enriched = []
    facts_ok = 0
    filings_ok = 0
    filings_partial = 0
    runway_available = 0
    warnings = list(discovery.warnings)

    for issuer_id in sorted(assessments):
        assessment = assessments[issuer_id]
        if assessment.triage_status not in {"REVIEW", "HIGH_REVIEW_PRIORITY"}:
            continue
        match = _CIK.fullmatch(issuer_id)
        if match is None:
            continue
        cik = match.group(1)
        local_warnings = []
        facts_count = None
        facts_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        facts: tuple[SecXbrlFact, ...] | None = None
        cash_runway = None
        filings = None
        financing_review_leads = ()

        # Keep source retrieval and derived runway assessment as separate failure
        # domains: valid CompanyFacts retrieval must not be relabelled as failed
        # merely because one malformed/unsupported observation blocks runway.
        try:
            fetched_facts = companyfacts_client.fetch(cik)
            if not isinstance(fetched_facts, (tuple, list)) or any(
                not isinstance(item, SecXbrlFact) for item in fetched_facts
            ):
                raise TypeError("CompanyFacts must return SecXbrlFact observations")
            if any(item.cik.zfill(10) != cik for item in fetched_facts):
                raise ValueError("CompanyFacts observation CIK mismatch")
            facts = tuple(fetched_facts)
            facts_count = len(facts)
            facts_ok += 1
        except Exception as exc:
            # Preserve the actionable identity-validation reason without leaking
            # arbitrary transport exception text or response payloads.
            detail = (
                "CIK mismatch"
                if isinstance(exc, ValueError) and "CIK mismatch" in str(exc)
                else type(exc).__name__
            )
            local_warnings.append(f"companyfacts unavailable ({detail})")

        if facts is not None:
            try:
                cash_runway = assess_cash_runway(facts, as_of)
                if cash_runway.status != "UNKNOWN":
                    runway_available += 1
            except Exception as exc:
                cash_runway = CashRunwayAssessment(
                    status="UNKNOWN", cash_value=None, average_daily_burn=None,
                    runway_months=None, cash_period_end=None, burn_period_ends=(),
                    source_urls=(), reason=f"Runway assessment unavailable ({type(exc).__name__})",
                )
                local_warnings.append("cash runway assessment unavailable; value retained as UNKNOWN")

        submission = submissions_by_issuer.get(issuer_id)
        if submission is None:
            local_warnings.append("recent filings unavailable (SEC discovery did not return a validated submissions record)")
        else:
            try:
                if str(submission.cik).zfill(10) != cik:
                    raise ValueError("SEC submissions CIK mismatch")
                filings = tuple({
                    "form": item.form,
                    "filing_date": item.filing_date,
                    "accession_number": item.accession_number,
                    "url": item.primary_doc_url,
                } for item in submission.recent_filings[:20])
                financing_review_leads = tuple({
                    "accession_number": lead.accession_number,
                    "form": lead.form,
                    "filing_date": lead.filing_date,
                    "category": lead.category,
                    "priority": lead.priority,
                    "reason": lead.reason,
                    "source_url": lead.source_url,
                } for lead in classify_financing_filings(submission.recent_filings[:20]))
                filings_ok += 1
                skipped_documents = getattr(submission, "skipped_primary_documents", None)
                invalid_skipped_count = (
                    not isinstance(skipped_documents, int)
                    or isinstance(skipped_documents, bool)
                    or skipped_documents < 0
                )
                if invalid_skipped_count:
                    filings_partial += 1
                    local_warnings.append(
                        "SEC submissions returned an invalid skipped-primary-document count; "
                        "filing coverage is partial"
                    )
                elif skipped_documents > 0:
                    filings_partial += 1
                    local_warnings.append(
                        f"{skipped_documents} unsafe SEC primary-document row(s) skipped; filing coverage is partial"
                    )
            except Exception as exc:
                local_warnings.append(f"recent filings unavailable ({type(exc).__name__})")
        skipped_documents = getattr(submission, "skipped_primary_documents", None)
        valid_zero_skips = (
            isinstance(skipped_documents, int)
            and not isinstance(skipped_documents, bool)
            and skipped_documents == 0
        )
        status = (
            "SUCCESS"
            if facts_count is not None and filings is not None and valid_zero_skips
            else "PARTIAL"
        )
        issuer_evidence = tuple(
            item for item in discovery.evidence if item.issuer_id == issuer_id
        )
        evidence_details = tuple({
            "evidence_type": item.evidence_type,
            "source_url": item.source_url,
            "observed_on": item.observed_on,
            "detail": item.detail,
        } for item in issuer_evidence)
        enriched.append(SecIssuerEnrichment(
            issuer_id=issuer_id,
            triage_status=assessment.triage_status,
            evidence_urls=assessment.source_urls,
            companyfacts_url=facts_url if facts_count is not None else None,
            companyfacts_count=facts_count,
            companyfacts_facts=facts,
            cash_runway=cash_runway,
            recent_filings=filings,
            status=status,
            warnings=tuple(local_warnings),
            verified_evidence_types=assessment.verified_evidence_types,
            independent_verified_sources=assessment.independent_verified_sources,
            financing_review_leads=financing_review_leads,
            evidence_details=evidence_details,
            instrument_review_leads=tuple({
                "instrument_type": item.instrument_type,
                "filing_form": item.filing_form,
                "filing_date": item.filing_date,
                "accession_number": item.accession_number,
                "source_url": item.source_url,
                "excerpt": item.excerpt,
                "status": item.status,
            } for item in discovery.instrument_review_leads if item.issuer_id == issuer_id)[:12],
        ))
        warnings.extend(f"{issuer_id}: {item}" for item in local_warnings)

    if discovery.status == "FAILED" or (enriched and facts_ok == 0 and filings_ok == 0):
        status = "FAILED"
    elif discovery.status != "SUCCESS" or any(item.status != "SUCCESS" for item in enriched):
        status = "PARTIAL"
    else:
        status = "SUCCESS" if enriched else "NO_REVIEW_LEADS"

    source_status = {
        "SEC_SUBMISSIONS_DISCOVERY": discovery.status,
        "SEC_COMPANYFACTS": "SUCCESS" if facts_ok == len(enriched) and enriched else (
            "NOT_ATTEMPTED" if not enriched else "PARTIAL" if facts_ok else "FAILED"
        ),
        "SEC_RECENT_FILINGS": "PARTIAL" if filings_partial else ("SUCCESS" if filings_ok == len(enriched) and enriched else (
            "NOT_ATTEMPTED" if not enriched else "PARTIAL" if filings_ok else "FAILED"
        )),
        "SEC_CASH_RUNWAY": "NOT_ATTEMPTED" if not enriched else (
            "AVAILABLE_FOR_SOME" if runway_available else "UNKNOWN"
        ),
    }
    return SecBiotechPipelineResult(
        as_of=as_of,
        status=status,
        universe_count=len(universe.issuers),
        discovery_status=discovery.status,
        enriched_count=len(enriched),
        issuers=tuple(enriched),
        source_status=source_status,
        warnings=tuple(warnings),
    )
