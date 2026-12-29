"""SEC-backed biotech lead discovery from issuer SIC classifications.

A matching SIC is verified evidence that the SEC reports that industry code, not proof
that an issuer is a biotechnology company. Results are review leads only.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re

from .adapters import AdapterBatch
from .biotech_candidates import BiotechEvidence, BiotechCandidateAssessment, assess_biotech_candidate
from .sec_sic import classify_sec_sic
from .sec_filing_evidence import extract_pipeline_disclosure_evidence
from .sec_instrument_evidence import SecInstrumentReviewLead, extract_sec_instrument_review_leads
from .sec_submissions import SecFiling


_CIK_ID = re.compile(r"^sec-cik-(\d{10})$")


@dataclass(frozen=True)
class SecBiotechDiscovery:
    assessments: tuple[BiotechCandidateAssessment, ...]
    evidence: tuple[BiotechEvidence, ...]
    attempted_issuers: int
    successful_issuers: int
    failed_issuer_ids: tuple[str, ...]
    skipped_issuer_ids: tuple[str, ...]
    status: str
    warnings: tuple[str, ...]
    submissions_by_issuer: tuple[tuple[str, object], ...]
    instrument_review_leads: tuple[SecInstrumentReviewLead, ...] = ()


def _safe_submissions_failure_code(exc: Exception) -> str:
    """Map known SEC parser failures to safe, stable codes without echoing payloads."""
    if not isinstance(exc, ValueError):
        return type(exc).__name__.lower()
    message = str(exc)
    known = (
        ("SEC submissions response CIK does not match", "cik_mismatch"),
        ("SEC recent filing columns have inconsistent lengths", "inconsistent_filing_columns"),
        ("Invalid SEC accession number", "invalid_accession"),
        ("Unsafe SEC primary document name", "unsafe_primary_document"),
        ("SEC filing form must be a non-empty string", "empty_filing_form"),
        ("CIK must be a positive integer", "invalid_cik"),
    )
    for prefix, code in known:
        if message.startswith(prefix):
            return code
    return "value_error_unclassified"


def _safe_primary_filing_failure_code(exc: Exception) -> str:
    """Return a stable, payload-free code for filing evidence failures."""
    if not isinstance(exc, ValueError):
        return type(exc).__name__.lower()
    message = str(exc)
    if message.startswith("SEC filing HTML parser rejected malformed document"):
        return "html_parser_rejected"
    if message.startswith("SEC filing body exceeds"):
        return "filing_body_too_large"
    if message.startswith("SEC response exceeds"):
        return "sec_response_too_large"
    if message.startswith("SEC transport accepts"):
        return "invalid_sec_url"
    return "value_error_unclassified"


def discover_sec_biotech_leads(
    universe: AdapterBatch,
    submissions_client,
    as_of: str,
    max_issuers: int | None = None,
) -> SecBiotechDiscovery:
    """Fetch SEC submissions/SIC for a bounded, deterministic issuer batch.

    Only official SEC SIC allowlist matches become verified *industry evidence*. Ticker
    and issuer names are never used as biotech evidence. Per-issuer failures are
    isolated and reflected in coverage; they never become negative classifications.
    """
    if not isinstance(universe, AdapterBatch):
        raise TypeError("universe must be a validated AdapterBatch")
    if universe.market.upper() != "US" or "SEC" not in universe.source_name.upper():
        raise ValueError("universe must be a US SEC issuer batch")
    try:
        parsed_as_of = date.fromisoformat(as_of)
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of must be a canonical ISO date") from exc
    if parsed_as_of.isoformat() != as_of:
        raise ValueError("as_of must be a canonical ISO date")
    if max_issuers is not None and (
        not isinstance(max_issuers, int) or isinstance(max_issuers, bool) or max_issuers <= 0
    ):
        raise ValueError("max_issuers must be a positive integer when supplied")
    if not callable(getattr(submissions_client, "fetch", None)):
        raise ValueError("submissions_client must provide fetch(cik)")

    ordered = tuple(sorted(universe.issuers, key=lambda issuer: issuer.issuer_id))
    selected = ordered if max_issuers is None else ordered[:max_issuers]
    skipped = tuple(item.issuer_id for item in ordered[len(selected):])
    evidence: list[BiotechEvidence] = []
    instrument_review_leads: list[SecInstrumentReviewLead] = []
    failed: list[str] = []
    partial_issuers: list[str] = []
    assessments: list[BiotechCandidateAssessment] = []
    successful = 0
    submissions_by_issuer: dict[str, object] = {}
    warnings: list[str] = list(universe.warnings)
    unsafe_primary_document_rows = 0
    unsafe_primary_document_issuers: list[str] = []

    for issuer in selected:
        match = _CIK_ID.fullmatch(issuer.issuer_id)
        if match is None:
            failed.append(issuer.issuer_id)
            warnings.append(f"{issuer.issuer_id}: issuer ID is not a canonical SEC CIK identity")
            continue
        try:
            submission = submissions_client.fetch(match.group(1))
            if str(submission.cik).zfill(10) != match.group(1):
                raise ValueError("SEC submissions response CIK does not match requested issuer")
            successful += 1
            submissions_by_issuer[issuer.issuer_id] = submission
            skipped_documents = getattr(submission, "skipped_primary_documents", None)
            if (
                not isinstance(skipped_documents, int)
                or isinstance(skipped_documents, bool)
                or skipped_documents < 0
            ):
                # A malformed coverage counter cannot be interpreted as zero:
                # keep the issuer's discovery result, but mark its document
                # coverage partial rather than silently claiming completeness.
                partial_issuers.append(issuer.issuer_id)
                warnings.append(
                    f"{issuer.issuer_id}: SEC submissions returned an invalid "
                    "skipped-primary-document count"
                )
            elif skipped_documents > 0:
                partial_issuers.append(issuer.issuer_id)
                unsafe_primary_document_rows += skipped_documents
                unsafe_primary_document_issuers.append(issuer.issuer_id)
            classification = classify_sec_sic(submission.sic, submission.sic_description)
            if classification.biotech_candidate:
                evidence.append(BiotechEvidence(
                    issuer_id=issuer.issuer_id,
                    evidence_type="INDUSTRY_CLASSIFICATION",
                    source_url=submission.source_url,
                    observed_on=as_of,
                    verified=True,
                    detail=(
                        f"SEC-reported SIC {classification.sic}"
                        + (f" ({classification.sic_description})" if classification.sic_description else "")
                        + "; candidate industry group only, not a definitive biotech classification"
                    ),
                ))
                # SIC is only a review lead. Strengthen it with one bounded, dated
                # primary filing body when the concrete SEC client exposes the
                # validated retrieval method. Never infer biotech activity from names.
                recent_filings = getattr(submission, "recent_filings", None)
                if recent_filings is not None:
                    fetch_document = getattr(submissions_client, "fetch_primary_document", None)
                    eligible = [
                        item for item in recent_filings
                        if isinstance(item, SecFiling)
                        and item.form.upper() in {"10-K", "10-Q", "20-F", "40-F", "6-K", "8-K"}
                        and isinstance(item.filing_date, str)
                        and item.filing_date <= as_of
                    ]
                    eligible.sort(
                        key=lambda item: (item.filing_date, item.accession_number),
                        reverse=True,
                    )
                    if not callable(fetch_document):
                        partial_issuers.append(issuer.issuer_id)
                        warnings.append(
                            f"{issuer.issuer_id}: SEC primary filing retrieval unavailable"
                        )
                    elif not eligible:
                        partial_issuers.append(issuer.issuer_id)
                        warnings.append(
                            f"{issuer.issuer_id}: no eligible SEC primary filing available for evidence review"
                        )
                    else:
                        # Review a small, deterministic recent filing window. A single
                        # latest filing may be a routine report with no pipeline section,
                        # while an earlier current-period filing can contain the relevant
                        # product disclosure. Keep the request budget bounded per issuer.
                        filing_window = eligible[:3]
                        extracted_for_issuer = 0
                        failed_documents = 0
                        for filing in filing_window:
                            try:
                                body = fetch_document(filing)
                                filing_evidence = extract_pipeline_disclosure_evidence(
                                    filing, body, as_of
                                )
                                evidence.extend(filing_evidence)
                                instrument_review_leads.extend(
                                    extract_sec_instrument_review_leads(
                                        issuer.issuer_id, filing, body, as_of
                                    )
                                )
                                extracted_for_issuer += len(filing_evidence)
                            except Exception as exc:
                                failed_documents += 1
                                warnings.append(
                                    f"{issuer.issuer_id}: SEC primary filing evidence unavailable "
                                    f"for {filing.form} filed {filing.filing_date} "
                                    f"({_safe_primary_filing_failure_code(exc)})"
                                )
                        if failed_documents:
                            partial_issuers.append(issuer.issuer_id)
                        if not extracted_for_issuer and not failed_documents:
                            warnings.append(
                                f"{issuer.issuer_id}: latest {len(filing_window)} eligible SEC "
                                "primary filings reviewed; no pipeline disclosure evidence extracted"
                            )
            elif classification.confidence == "UNKNOWN":
                warnings.append(f"{issuer.issuer_id}: SEC SIC is unavailable")
        except Exception as exc:
            failed.append(issuer.issuer_id)
            code = _safe_submissions_failure_code(exc)
            warnings.append(f"{issuer.issuer_id}: SEC submissions lookup failed ({code})")

    evidence_by_issuer: dict[str, list[BiotechEvidence]] = {}
    for item in evidence:
        evidence_by_issuer.setdefault(item.issuer_id, []).append(item)
    for issuer in selected:
        assessments.append(assess_biotech_candidate(
            issuer.issuer_id, tuple(evidence_by_issuer.get(issuer.issuer_id, ()))
        ))

    if unsafe_primary_document_rows:
        issuer_sample = ", ".join(unsafe_primary_document_issuers[:5])
        omitted_issuers = max(0, len(unsafe_primary_document_issuers) - 5)
        suffix = f"; plus {omitted_issuers} more issuer(s)" if omitted_issuers else ""
        warnings.append(
            f"{unsafe_primary_document_rows} unsafe SEC primary-document row(s) skipped "
            f"across {len(unsafe_primary_document_issuers)} issuer(s); "
            f"sample CIK identities: {issuer_sample}{suffix}"
        )

    status = "EMPTY_UNIVERSE" if not ordered else (
        "FAILED" if selected and not successful else (
            "PARTIAL" if failed or skipped or partial_issuers or universe.warnings else "SUCCESS"
        )
    )
    if skipped:
        warnings.append(f"{len(skipped)} issuer(s) skipped by deterministic max_issuers bound")
    return SecBiotechDiscovery(
        assessments=tuple(sorted(assessments, key=lambda item: item.issuer_id)),
        evidence=tuple(sorted(evidence, key=lambda item: (item.issuer_id, item.source_url))),
        attempted_issuers=len(selected),
        successful_issuers=successful,
        failed_issuer_ids=tuple(sorted(failed)),
        skipped_issuer_ids=skipped,
        status=status,
        warnings=tuple(warnings),
        submissions_by_issuer=tuple(sorted(submissions_by_issuer.items())),
        instrument_review_leads=tuple(sorted(
            instrument_review_leads,
            key=lambda item: (item.issuer_id, item.filing_date, item.instrument_type, item.accession_number),
        )),
    )
