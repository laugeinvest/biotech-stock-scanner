"""Evidence-preserving bridge from SEC enrichment and trial review leads to report artifacts.

This adapter intentionally does not invent scores or infer trial ownership. It joins
only canonical issuer IDs, keeps sponsor similarity review-only, and delegates
serialization/status classification to the existing deterministic report module.
"""
from __future__ import annotations

from datetime import date
import re
from typing import Any
from urllib.parse import urlparse

from .clinical_enrichment import ClinicalTrialsEnrichment
from .report import build_scan_report
from .models import DilutionInstrument, IntelligenceCard, EvidenceLevel
from .dilution import summarize_instruments



def _candidate_source_coverage(row: Any, clinical_state: str) -> dict[str, Any]:
    """Measure observable source-domain availability, not evidence quality or merit.

    Seven domains are tracked independently. FDA and instrument reconciliation
    remain unavailable until their dedicated source pipelines exist; they are
    never inferred from generic filing hits.
    """
    evidence_types = getattr(row, "verified_evidence_types", ())
    # Industry classification (including SIC) verifies an industry code, not
    # biotech-specific activity. Only issuer/product/pipeline disclosures count
    # as biotech-specific coverage; clinical sponsor-name matches remain review-only.
    biotech_specific_types = {
        "OFFICIAL_COMPANY_DESCRIPTION",
        "PIPELINE_DISCLOSURE",
        "REGULATORY_PRODUCT",
    }
    has_biotech_specific_evidence = bool(set(evidence_types) & biotech_specific_types)
    independent_sources = getattr(row, "independent_verified_sources", None)
    facts_count = getattr(row, "companyfacts_count", None)
    checks = {
        "biotech_evidence": has_biotech_specific_evidence and isinstance(independent_sources, int)
            and not isinstance(independent_sources, bool) and independent_sources > 0,
        "companyfacts": isinstance(facts_count, int) and not isinstance(facts_count, bool)
            and facts_count > 0,
        "recent_filings": bool(getattr(row, "recent_filings", None)),
        "cash_runway_assessment": (
            getattr(row, "cash_runway", None) is not None
            and getattr(row.cash_runway, "status", "UNKNOWN") == "ESTIMATED_HISTORICAL_RUN_RATE"
        ),
        "clinical_trials_source": clinical_state in {"SUCCESS", "COMPLETE"},
        "fda_catalyst_assessment": False,
        "instrument_dilution_reconciliation": False,
    }
    available = sum(checks.values())
    return {
        "available_domains": available,
        "total_domains": len(checks),
        "ratio": available / len(checks),
        "components": checks,
        "method": "available_source_domains_divided_by_7; availability_only_not_quality",
    }



_INSTRUMENT_TYPES = frozenset({"WARRANT", "CONVERTIBLE", "ATM", "EQUITY_FACILITY"})
_ACCESSION = re.compile(r"^\d{10}-\d{2}-\d{6}$")
_ISSUER_ID = re.compile(r"^sec-cik-(\d{10})$")


def _validated_instrument_review_leads(row: Any, as_of: str) -> list[dict[str, str]]:
    """Validate filing-body review leads before they cross into report artifacts.

    These rows remain review-only and can never be promoted to reconciled dilution
    instruments by this serializer.
    """
    raw = getattr(row, "instrument_review_leads", ()) or ()
    if not isinstance(raw, (tuple, list)):
        raise TypeError("SEC instrument review leads must be a sequence")
    issuer_match = _ISSUER_ID.fullmatch(getattr(row, "issuer_id", ""))
    if raw and issuer_match is None:
        raise ValueError("SEC instrument review leads require a canonical SEC CIK issuer ID")
    validated = []
    seen = set()
    for item in raw[:12]:
        if not isinstance(item, dict):
            raise TypeError("SEC instrument review lead must be a mapping")
        instrument_type = item.get("instrument_type")
        filing_form = item.get("filing_form")
        filing_date = item.get("filing_date")
        accession = item.get("accession_number")
        source_url = item.get("source_url")
        excerpt = item.get("excerpt")
        status = item.get("status")
        if instrument_type not in _INSTRUMENT_TYPES:
            raise ValueError("SEC instrument review lead has an unsupported instrument type")
        if not isinstance(filing_form, str) or not filing_form.strip():
            raise ValueError("SEC instrument review lead requires a filing form")
        try:
            filed_on = date.fromisoformat(filing_date)
        except (TypeError, ValueError) as exc:
            raise ValueError("SEC instrument review lead requires a canonical filing date") from exc
        if filed_on.isoformat() != filing_date or filing_date > as_of:
            raise ValueError("SEC instrument review lead filing date is invalid or after report date")
        if not isinstance(accession, str) or not _ACCESSION.fullmatch(accession):
            raise ValueError("SEC instrument review lead requires a canonical accession number")
        parsed = urlparse(source_url) if isinstance(source_url, str) else None
        cik = issuer_match.group(1)
        accession_digits = accession.replace("-", "")
        expected_prefix = f"/Archives/edgar/data/{int(cik)}/{accession_digits}/"
        try:
            port = parsed.port if parsed is not None else None
        except ValueError:
            port = -1
        document_name = parsed.path[len(expected_prefix):] if parsed and parsed.path.startswith(expected_prefix) else ""
        if (
            parsed is None or parsed.scheme != "https" or parsed.hostname != "www.sec.gov"
            or port not in (None, 443)
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment
            or not document_name or "/" in document_name
            or not re.fullmatch(r"[A-Za-z0-9._-]+", document_name)
            or document_name in {".", ".."}
        ):
            raise ValueError("SEC instrument review lead URL does not match issuer CIK and accession")
        if not isinstance(excerpt, str) or not excerpt.strip() or len(excerpt) > 650:
            raise ValueError("SEC instrument review lead excerpt must contain 1 to 650 characters")
        if status != "REVIEW_ONLY_NOT_RECONCILED":
            raise ValueError("SEC instrument review lead cannot claim reconciled dilution status")
        key = (instrument_type, accession, source_url, excerpt.casefold())
        if key in seen:
            continue
        seen.add(key)
        validated.append({
            "instrument_type": instrument_type,
            "filing_form": filing_form.strip(),
            "filing_date": filing_date,
            "accession_number": accession,
            "source_url": source_url,
            "excerpt": excerpt.strip(),
            "status": "REVIEW_ONLY_NOT_RECONCILED",
        })
    return validated



def build_sec_biotech_report(
    pipeline_result: Any,
    as_of: str,
    clinical_result: ClinicalTrialsEnrichment | None = None,
    warnings: tuple[str, ...] = (),
    intelligence_cards: dict[str, Any] | None = None,
    dilution_instruments: dict[str, tuple[DilutionInstrument, ...]] | None = None,
    basic_shares: dict[str, int | None] | None = None,
) -> dict[str, Any]:
    """Build a report envelope from actual SEC enrichment and optional trial leads.

    Opportunity, risk, confidence and coverage stay UNKNOWN until an independently
    validated scoring stage supplies them. A sponsor-name match is never upgraded
    to confirmed attribution.
    """
    parsed = date.fromisoformat(as_of)
    if parsed.isoformat() != as_of:
        raise ValueError("as_of must be a canonical ISO date")
    if getattr(pipeline_result, "as_of", None) != as_of:
        raise ValueError("pipeline result date must match report date")
    issuers = getattr(pipeline_result, "issuers", None)
    if not isinstance(issuers, (tuple, list)):
        raise TypeError("pipeline result must expose an issuer sequence")
    source_status = dict(getattr(pipeline_result, "source_status", {}))
    # The report envelope requires one aggregate SEC state. Preserve each
    # component state while deriving SEC only from the actual SEC stages.
    sec_components = {
        key: value.upper()
        for key, value in source_status.items()
        if key.startswith("SEC_")
    }
    if sec_components:
        required_sec = {
            "SEC_SUBMISSIONS_DISCOVERY",
            "SEC_COMPANYFACTS",
            "SEC_RECENT_FILINGS",
        }
        # A missing SEC stage is not silently treated as a successful aggregate.
        # Older callers without a filings status remain PARTIAL until the report
        # can prove that recent filing enrichment was attempted and completed.
        count = getattr(pipeline_result, "universe_count", None)
        valid_count = isinstance(count, int) and not isinstance(count, bool) and count > 0
        # Legacy reports may omit the count when all required stages completed.
        invalid_empty_scan = not issuers and hasattr(pipeline_result, "universe_count") and not valid_count
        no_review_leads_after_complete_discovery = (
            not issuers
            and getattr(pipeline_result, "status", None) == "NO_REVIEW_LEADS"
            and valid_count
            and sec_components.get("SEC_SUBMISSIONS_DISCOVERY") in {"SUCCESS", "COMPLETE"}
        )
        if any(value in {"FAILED", "ERROR", "UNAVAILABLE"} for value in sec_components.values()):
            source_status["SEC"] = "FAILED"
        elif no_review_leads_after_complete_discovery or (
            not invalid_empty_scan and required_sec.issubset(sec_components) and all(
                sec_components[key] in {"SUCCESS", "COMPLETE"} for key in required_sec
            )
        ):
            # CompanyFacts and filing enrichment are not applicable when a complete
            # SEC discovery pass produced no evidence-qualified review leads.
            source_status["SEC"] = "SUCCESS"
        else:
            source_status["SEC"] = "PARTIAL"
    if clinical_result is None:
        source_status["CLINICALTRIALS_GOV"] = "NOT_ATTEMPTED"
        studies_by_id = {}
        matches_by_issuer = {}
        clinical_warnings = ()
    else:
        if not isinstance(clinical_result, ClinicalTrialsEnrichment):
            raise TypeError("clinical_result must be ClinicalTrialsEnrichment")
        expected_issuer_ids = {row.issuer_id for row in issuers}
        covered_issuer_ids = {row.issuer_id for row in clinical_result.coverage}
        if not expected_issuer_ids and not clinical_result.errors:
            # An empty SEC lead set means no clinical queries were applicable.
            # Do not turn an empty batch into a false SUCCESS source observation.
            source_status["CLINICALTRIALS_GOV"] = "NOT_APPLICABLE_NO_SEC_REVIEW_LEADS"
        else:
            incomplete = (
                covered_issuer_ids != expected_issuer_ids
                or any(row.state != "SUCCESS" for row in clinical_result.coverage)
                or bool(clinical_result.errors)
            )
            source_status["CLINICALTRIALS_GOV"] = "PARTIAL" if incomplete else "SUCCESS"
        studies_by_id = {study.nct_id: study for study in clinical_result.studies}
        matches_by_issuer = {}
        for match in clinical_result.sponsor_matches:
            matches_by_issuer.setdefault(match.issuer_id, []).append(match)
        clinical_warnings = tuple(clinical_result.errors)

    cards = {} if intelligence_cards is None else dict(intelligence_cards)
    instrument_rows = {} if dilution_instruments is None else dict(dilution_instruments)
    shares_by_issuer = {} if basic_shares is None else dict(basic_shares)
    issuer_ids = {row.issuer_id for row in issuers}
    if set(instrument_rows) - issuer_ids or set(shares_by_issuer) - issuer_ids:
        raise ValueError("dilution inputs contain issuer IDs absent from SEC pipeline")
    if set(instrument_rows) != set(shares_by_issuer):
        raise ValueError("each dilution instrument set requires an explicit basic_shares entry (which may be None)")
    for issuer_id, instruments in instrument_rows.items():
        if not isinstance(instruments, (tuple, list)) or not instruments or any(
            not isinstance(item, DilutionInstrument) for item in instruments
        ):
            raise TypeError("dilution inputs must contain non-empty sequences of DilutionInstrument records")
        if any(not item.source_url.startswith("https://") for item in instruments):
            raise ValueError("dilution instruments require HTTPS source documents")
    for issuer_id, shares in shares_by_issuer.items():
        if shares is not None and (not isinstance(shares, int) or isinstance(shares, bool) or shares < 0):
            raise ValueError("basic shares must be a non-negative integer or None")
    if set(cards) - issuer_ids:
        raise ValueError("intelligence cards contain issuer IDs absent from SEC pipeline")
    for issuer_id, card in cards.items():
        if not isinstance(card, IntelligenceCard):
            raise TypeError("intelligence cards must be validated IntelligenceCard instances")
        if getattr(card, "issuer_id", None) != issuer_id:
            raise ValueError("intelligence card key must match its issuer_id")
        if getattr(card, "as_of", None) != as_of:
            raise ValueError("intelligence card date must match report date")
        scored_signals = [signal for signal in card.signals if signal.value is not None]
        if (card.opportunity_score is not None or card.risk_score is not None) and not scored_signals:
            raise ValueError("scored intelligence card must retain its scored evidence signals")
        for signal in scored_signals:
            if (
                signal.evidence_level == EvidenceLevel.UNKNOWN
                or signal.direction == "UNKNOWN"
                or not signal.evidence
                or any(
                    not isinstance(evidence.url, str) or not evidence.url.startswith("https://")
                    for evidence in signal.evidence
                )
            ):
                raise ValueError(
                    f"scored intelligence card signal requires known direction and HTTPS evidence: {signal.name}"
                )

    clinical_coverage_by_issuer = {
        item.issuer_id: item.state for item in (clinical_result.coverage if clinical_result else ())
    }
    # Validate provenance on every SEC enrichment row before filtering the
    # analysis set. Otherwise malformed URLs/types on SIC-only review leads
    # would be silently hidden by the biotech-specific candidate gate.
    for row in issuers:
        evidence_urls = getattr(row, "evidence_urls", None)
        if not isinstance(evidence_urls, (tuple, list)):
            raise TypeError("SEC biotech evidence URLs must be a sequence")
        if any(not isinstance(url, str) or not url.startswith("https://") for url in evidence_urls):
            raise ValueError("SEC biotech evidence requires HTTPS source URLs")
        evidence_types = tuple(getattr(row, "verified_evidence_types", ()))
        if any(not isinstance(item, str) or not item.strip() for item in evidence_types):
            raise ValueError("verified biotech evidence types must be non-empty strings")
        independent_sources = getattr(row, "independent_verified_sources", None)
        if isinstance(independent_sources, bool):
            independent_sources = None
        elif independent_sources is not None and (
            not isinstance(independent_sources, int) or independent_sources < 0
        ):
            raise ValueError("independent verified source count must be a non-negative integer or None")
        # Every asserted SEC evidence category/source count needs provenance,
        # including industry-code-only review leads that are not promoted to
        # biotech analysis candidates. Filtering must never hide an unreferenced
        # evidence claim from validation.
        has_verified_source_claim = bool(evidence_types) or (
            isinstance(independent_sources, int)
            and not isinstance(independent_sources, bool)
            and independent_sources > 0
        )
        if has_verified_source_claim and not evidence_urls:
            raise ValueError("verified SEC evidence requires at least one HTTPS evidence URL")

    # Keep the SEC review queue broader than the candidate-analysis set.
    # SIC/industry-code-only issuers remain visible in aggregate lead counts,
    # but must not be presented as biotech candidates or inflate score coverage.
    biotech_specific_types = {
        "OFFICIAL_COMPANY_DESCRIPTION",
        "PIPELINE_DISCLOSURE",
        "REGULATORY_PRODUCT",
    }
    biotech_candidate_issuers = tuple(
        row for row in issuers
        if set(getattr(row, "verified_evidence_types", ())) & biotech_specific_types
    )
    candidates = []
    for row in sorted(biotech_candidate_issuers, key=lambda item: item.issuer_id):
        evidence_urls = getattr(row, "evidence_urls", None)
        if not isinstance(evidence_urls, (tuple, list)):
            raise TypeError("SEC biotech evidence URLs must be a sequence")
        if any(not isinstance(url, str) or not url.startswith("https://") for url in evidence_urls):
            raise ValueError("SEC biotech evidence requires HTTPS source URLs")
        evidence_types = tuple(getattr(row, "verified_evidence_types", ()))
        if any(not isinstance(item, str) or not item.strip() for item in evidence_types):
            raise ValueError("verified biotech evidence types must be non-empty strings")
        independent_sources = getattr(row, "independent_verified_sources", None)
        # bool is an int subclass in Python, but it is not a meaningful source
        # count. Treat it as unavailable so coverage remains false rather than
        # turning a malformed count into either evidence or a hard scan failure.
        if isinstance(independent_sources, bool):
            independent_sources = None
        elif independent_sources is not None and (
            not isinstance(independent_sources, int) or independent_sources < 0
        ):
            raise ValueError("independent verified source count must be a non-negative integer or None")
        if (evidence_types or (independent_sources is not None and independent_sources > 0)) and not evidence_urls:
            raise ValueError("verified biotech evidence requires at least one HTTPS evidence URL")
        urls = list(evidence_urls)
        evidence_details = tuple(getattr(row, "evidence_details", ()))
        normalized_evidence_details = []
        for item in evidence_details:
            if not isinstance(item, dict):
                raise TypeError("SEC evidence details must be mappings")
            source_url = item.get("source_url")
            evidence_type = item.get("evidence_type")
            observed_on = item.get("observed_on")
            detail = item.get("detail")
            if not isinstance(source_url, str) or not source_url.startswith("https://"):
                raise ValueError("SEC evidence detail requires an HTTPS source URL")
            if not isinstance(evidence_type, str) or not evidence_type.strip():
                raise ValueError("SEC evidence detail requires a non-empty evidence type")
            if not isinstance(observed_on, str) or not isinstance(detail, str) or not detail.strip():
                raise ValueError("SEC evidence detail requires observed date and non-empty excerpt")
            normalized_evidence_details.append({
                "evidence_type": evidence_type,
                "source_url": source_url,
                "observed_on": observed_on,
                "detail": detail[:700],
            })
            urls.append(source_url)
        if row.companyfacts_url:
            urls.append(row.companyfacts_url)
        for filing in row.recent_filings or ():
            url = filing.get("url")
            if isinstance(url, str):
                urls.append(url)
        financing_review_leads = tuple(getattr(row, "financing_review_leads", ()))
        for lead in financing_review_leads:
            source_url = lead.get("source_url") if isinstance(lead, dict) else None
            if isinstance(source_url, str):
                urls.append(source_url)
        runway = row.cash_runway
        if runway is not None:
            urls.extend(runway.source_urls)
        trial_rows = []
        for match in sorted(matches_by_issuer.get(row.issuer_id, ()), key=lambda item: item.nct_id):
            study = studies_by_id.get(match.nct_id)
            if study is None:
                continue
            urls.append(study.source_url)
            trial_rows.append({
                "nct_id": study.nct_id,
                "title": study.title,
                "phase": list(study.phase),
                "overall_status": study.overall_status,
                "primary_completion_date": study.primary_completion_date,
                "sponsor_name": study.sponsor_name,
                "sponsor_match_status": match.status,
                "sponsor_similarity": match.similarity,
                "sponsor_attribution": "REVIEW_ONLY_NOT_CONFIRMED",
                "source_url": study.source_url,
                "warning": match.warning,
            })
        evidence_types = tuple(getattr(row, "verified_evidence_types", ()))
        independent_sources = getattr(row, "independent_verified_sources", None)
        evidence_detail = (
            "Verified SEC evidence categories: " + ", ".join(evidence_types)
            if evidence_types else "Verified biotech-specific evidence categories: UNKNOWN"
        )
        source_detail = (
            f"Independent verified source domains: {independent_sources}"
            if isinstance(independent_sources, int) and not isinstance(independent_sources, bool)
            else "Independent verified source domains: UNKNOWN"
        )
        rationale = (
            f"SEC evidence-backed review lead; triage={row.triage_status}. "
            f"{evidence_detail}. {source_detail}. "
            "SIC-based evidence alone is a review signal, not a definitive biotech classification."
        )
        card = cards.get(row.issuer_id)
        disclosed_instruments = instrument_rows.get(row.issuer_id)
        if disclosed_instruments is None:
            dilution_payload = {
                "status": "NOT_ASSESSED_NO_DOCUMENTED_INSTRUMENT_RECONCILIATION",
                "instruments": [],
            }
        else:
            dilution_summary = summarize_instruments(
                disclosed_instruments, shares_by_issuer[row.issuer_id], parsed
            )
            dilution_payload = {
                "status": dilution_summary.status,
                "summary": dilution_summary,
                "instruments": list(disclosed_instruments),
            }
            urls.extend(item.source_url for item in disclosed_instruments)
        source_coverage = _candidate_source_coverage(
            row, clinical_coverage_by_issuer.get(row.issuer_id, "NOT_ATTEMPTED")
        )
        source_coverage["components"]["instrument_dilution_reconciliation"] = (
            disclosed_instruments is not None
            and dilution_payload["status"] == "GROSS_SHARE_LEDGER_COMPLETE"
        )
        source_coverage["available_domains"] = sum(source_coverage["components"].values())
        source_coverage["ratio"] = source_coverage["available_domains"] / source_coverage["total_domains"]
        unique_urls = sorted(set(urls))
        candidates.append({
            "issuer_id": row.issuer_id,
            "triage_status": row.triage_status,
            "verified_evidence_types": list(evidence_types),
            "evidence_details": normalized_evidence_details,
            "independent_verified_sources": independent_sources,
            "rationale": rationale,
            "source_urls": unique_urls,
            "recent_filings": list(row.recent_filings or ()),
            "financing_review_leads": list(financing_review_leads),
            # Filing-body matches are review leads only; they are not parsed or
            # counted as verified outstanding instruments or dilution quantities.
            "instrument_document_review_leads": _validated_instrument_review_leads(row, as_of),
            "companyfacts_count": row.companyfacts_count,
            "cash_runway": runway,
            "clinical_trials": trial_rows,
            "fda_catalysts": [],
            "fda_catalyst_status": "NOT_ASSESSED_NO_FDA_SOURCE_IN_PIPELINE",
            "dilution": dilution_payload,
            "opportunity_score": card.opportunity_score if card is not None else None,
            "risk_score": card.risk_score if card is not None else None,
            "evidence_confidence": card.evidence_confidence if card is not None else None,
            "data_coverage": card.data_coverage if card is not None else source_coverage["ratio"],
            "source_coverage": source_coverage,
            "score_status": (
                "VALIDATED_INTELLIGENCE_CARD"
                if card is not None and (card.opportunity_score is not None or card.risk_score is not None)
                else "VALIDATED_SIGNAL_CARD_INCOMPLETE"
                if card is not None and bool(card.signals)
                else "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
            ),
            "intelligence_card": ({
                "methodology_version": card.methodology_version,
                "signals": card.signals,
                "warnings": card.warnings,
            } if card is not None else None),
            "warnings": list(row.warnings),
        })
    combined_warnings = tuple(warnings) + tuple(getattr(pipeline_result, "warnings", ())) + clinical_warnings
    report = build_scan_report(
        as_of=as_of,
        candidates=candidates,
        source_status=source_status,
        warnings=combined_warnings,
    )
    # Distinguish the total SEC review queue from leads with actual product or
    # pipeline disclosure. An SIC industry match alone must not be presented as
    # biotech-specific evidence or silently inflate the stronger-evidence count.
    report["review_lead_count"] = len(issuers)
    report["biotech_specific_evidence_lead_count"] = sum(
        bool(set(getattr(row, "verified_evidence_types", ())) & biotech_specific_types)
        for row in issuers
    )
    report["industry_only_review_lead_count"] = sum(
        "INDUSTRY_CLASSIFICATION" in set(getattr(row, "verified_evidence_types", ()))
        and not (set(getattr(row, "verified_evidence_types", ())) & biotech_specific_types)
        for row in issuers
    )
    # Publish explicit score and enrichment counts alongside the candidate total.
    # This prevents a successful artifact upload or a large review queue from being
    # mistaken for a scored biotech scan.
    score_statuses = sorted({candidate["score_status"] for candidate in candidates})
    report["analysis_counts"] = {
        "opportunity_score_available": sum(
            candidate["opportunity_score"] is not None for candidate in candidates
        ),
        "risk_score_available": sum(
            candidate["risk_score"] is not None for candidate in candidates
        ),
        "evidence_confidence_available": sum(
            candidate["evidence_confidence"] is not None for candidate in candidates
        ),
        "validated_intelligence_cards": sum(
            candidate["score_status"] == "VALIDATED_INTELLIGENCE_CARD"
            for candidate in candidates
        ),
        "incomplete_signal_cards": sum(
            candidate["score_status"] == "VALIDATED_SIGNAL_CARD_INCOMPLETE"
            for candidate in candidates
        ),
        "without_validated_signal_card": sum(
            candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
            for candidate in candidates
        ),
        "score_status_counts": {
            status: sum(candidate["score_status"] == status for candidate in candidates)
            for status in score_statuses
        },
        "candidates_with_clinical_trial_review_leads": sum(
            bool(candidate["clinical_trials"]) for candidate in candidates
        ),
        "clinical_trial_review_lead_count": sum(
            len(candidate["clinical_trials"]) for candidate in candidates
        ),
        "cash_runway_status_counts": {
            status: sum(
                (getattr(candidate.get("cash_runway"), "status", None) or "NOT_AVAILABLE") == status
                for candidate in candidates
            )
            for status in sorted({
                getattr(candidate.get("cash_runway"), "status", None) or "NOT_AVAILABLE"
                for candidate in candidates
            })
        },
        "dilution_status_counts": {
            status: sum(candidate["dilution"]["status"] == status for candidate in candidates)
            for status in sorted({candidate["dilution"]["status"] for candidate in candidates})
        },
    }
    # Expose per-candidate analysis completeness without inventing scores or
    # promoting partial source coverage into an investment signal. These states
    # make the remaining vertical-pipeline gaps machine-readable for reports.
    completeness_counts = {
        "scoring_complete": 0,
        "scoring_unavailable": 0,
        "runway_assessed": 0,
        "dilution_reconciled": 0,
        "fda_assessed": 0,
        "clinical_source_complete": 0,
    }
    for candidate in candidates:
        score_complete = (
            candidate["opportunity_score"] is not None
            and candidate["risk_score"] is not None
            and candidate["evidence_confidence"] is not None
        )
        runway = candidate.get("cash_runway")
        runway_status = getattr(runway, "status", "NOT_AVAILABLE") if runway is not None else "NOT_AVAILABLE"
        dilution_status = candidate["dilution"]["status"]
        fda_status = candidate["fda_catalyst_status"]
        clinical_complete = candidate["source_coverage"]["components"]["clinical_trials_source"]
        candidate["analysis_completeness"] = {
            "scoring": "COMPLETE" if score_complete else (
                "UNAVAILABLE" if candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
                else "PARTIAL"
            ),
            "cash_runway": "ASSESSED" if runway_status == "ESTIMATED_HISTORICAL_RUN_RATE" else "NOT_AVAILABLE",
            "dilution": "RECONCILED" if dilution_status == "GROSS_SHARE_LEDGER_COMPLETE" else "PARTIAL_OR_UNAVAILABLE",
            "fda_catalysts": "ASSESSED" if fda_status in {"SUCCESS", "COMPLETE", "ASSESSED"} else "NOT_ASSESSED",
            "clinical_trials": "SOURCE_COMPLETE" if clinical_complete else "PARTIAL_OR_UNAVAILABLE",
        }
        completeness_counts["scoring_complete"] += int(score_complete)
        completeness_counts["scoring_unavailable"] += int(not score_complete)
        completeness_counts["runway_assessed"] += int(candidate["analysis_completeness"]["cash_runway"] == "ASSESSED")
        completeness_counts["dilution_reconciled"] += int(candidate["analysis_completeness"]["dilution"] == "RECONCILED")
        completeness_counts["fda_assessed"] += int(candidate["analysis_completeness"]["fda_catalysts"] == "ASSESSED")
        completeness_counts["clinical_source_complete"] += int(clinical_complete)
    report["analysis_completeness_counts"] = completeness_counts
    # build_scan_report serializes candidate mappings into fresh JSON-safe rows.
    # The completeness fields above are added after that serialization, so copy
    # them into the published rows explicitly rather than mutating only the
    # pre-serialization input objects.
    completeness_by_issuer = {
        candidate["issuer_id"]: candidate["analysis_completeness"]
        for candidate in candidates
    }
    for report_candidate in report["candidates"]:
        report_candidate["analysis_completeness"] = completeness_by_issuer[
            report_candidate["issuer_id"]
        ]
    return report
