"""One-command, read-only SEC biotech scan that writes dated JSON and Markdown.

This command composes the existing SEC universe, submissions/SIC triage,
CompanyFacts/runway, ClinicalTrials.gov review leads and report serializers.
It does not fabricate intelligence scores or claim a complete scan when bounded.
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from v36.clinical_enrichment import (
    ClinicalIssuerCoverage, ClinicalTrialsEnrichment,
    enrich_issuers_with_clinical_trials,
)
from v36.clinical_trials import ClinicalTrialsClient
from v36.report import build_scan_report, write_scan_report
from v36.sec_biotech_pipeline import run_sec_biotech_enrichment
from v36.sec_biotech_report import build_sec_biotech_report
from v36.sec_edgar import SecEdgarAdapter
from v36.sec_submissions import SecSubmissionsClient
from v36.sec_xbrl import SecCompanyFactsClient
from v36.models import Signal
from v36.scoring import build_intelligence_card
from v36.sec_financial_signals import build_sec_financial_signals

_TZ = ZoneInfo("Europe/Copenhagen")

# Trial sponsor-name searches are useful review leads only after SEC evidence has
# established an issuer-specific product/pipeline context. Searching every SIC-only
# issuer creates a large, low-specificity query load and can surface unrelated trials.
_CLINICAL_ELIGIBLE_EVIDENCE = frozenset({
    "OFFICIAL_COMPANY_DESCRIPTION",
    "PIPELINE_DISCLOSURE",
    "REGULATORY_PRODUCT",
})


def partition_clinical_review_issuers(issuer_rows):
    """Return evidence-qualified issuers and explicit NOT_RUN rows, in stable order."""
    eligible = []
    skipped = []
    for row in sorted(issuer_rows, key=lambda item: item.issuer_id):
        evidence_types = set(getattr(row, "verified_evidence_types", ()))
        if evidence_types & _CLINICAL_ELIGIBLE_EVIDENCE:
            eligible.append(row)
        else:
            skipped.append(row)
    return tuple(eligible), tuple(skipped)



def resolve_clinical_review_issuers(issuer_rows, issuer_by_id):
    """Resolve evidence-qualified SEC enrichment rows to canonical Issuer records."""
    eligible_rows, skipped_rows = partition_clinical_review_issuers(issuer_rows)
    missing = tuple(
        row.issuer_id for row in eligible_rows
        if row.issuer_id not in issuer_by_id
    )
    if missing:
        raise ValueError("clinical review lead is missing from the SEC issuer universe")
    return (
        tuple(issuer_by_id[row.issuer_id] for row in eligible_rows),
        skipped_rows,
    )


def run_scan(
    batch,
    submissions_client,
    companyfacts_client,
    clinical_client,
    as_of: str,
    output_dir: str | Path,
    max_issuers: int | None = None,
    intelligence_cards: dict[str, Any] | None = None,
    dilution_instruments: dict[str, tuple] | None = None,
    basic_shares: dict[str, int | None] | None = None,
    signals_by_issuer: dict[str, tuple[Signal, ...]] | None = None,
    risk_signals_by_issuer: dict[str, tuple[Signal, ...]] | None = None,
):
    """Run the composed pipeline with injectable clients for deterministic tests."""
    result = run_sec_biotech_enrichment(
        batch, submissions_client, companyfacts_client, as_of,
        max_issuers=max_issuers,
    )
    candidate_ids = {row.issuer_id for row in result.issuers}
    # Production default: derive only a narrow, source-backed FCF sign input.
    # One financial dimension is deliberately insufficient for an opportunity score.
    if intelligence_cards is None and signals_by_issuer is None and risk_signals_by_issuer is None:
        generated = {}
        for row in result.issuers:
            if row.companyfacts_facts:
                signal = build_sec_financial_signals(row.companyfacts_facts, as_of)
                if signal is not None:
                    generated[row.issuer_id] = (signal,)
        signals_by_issuer = generated
    issuer_by_id = {issuer.issuer_id: issuer for issuer in batch.issuers}
    candidate_rows = tuple(
        row for row in result.issuers if row.issuer_id in issuer_by_id
    )
    # SEC enrichment rows carry evidence; ClinicalTrials.gov requires canonical
    # Issuer records for legal-name/alias matching. Resolve only by SEC CIK identity.
    clinical_eligible, clinical_not_run = resolve_clinical_review_issuers(
        candidate_rows, issuer_by_id
    )
    clinical = enrich_issuers_with_clinical_trials(
        clinical_eligible, clinical_client
    )
    if clinical_not_run:
        # Keep every SEC candidate visible in clinical coverage. A skipped search
        # is NOT_RUN, never a negative trial finding or successful coverage.
        clinical = ClinicalTrialsEnrichment(
            studies=clinical.studies,
            sponsor_matches=clinical.sponsor_matches,
            coverage=clinical.coverage + tuple(
                ClinicalIssuerCoverage(
                    row.issuer_id,
                    "NOT_RUN",
                    0,
                    0,
                    ("ClinicalTrials.gov search not run: no verified SEC biotech-specific product/pipeline evidence",),
                )
                for row in clinical_not_run
            ),
            conflicted_study_ids=clinical.conflicted_study_ids,
            errors=clinical.errors,
        )
    if intelligence_cards is not None and (signals_by_issuer is not None or risk_signals_by_issuer is not None):
        raise ValueError("supply validated intelligence_cards or signal inputs, not both")
    if signals_by_issuer is not None or risk_signals_by_issuer is not None:
        signal_rows = {} if signals_by_issuer is None else dict(signals_by_issuer)
        risk_rows = {} if risk_signals_by_issuer is None else dict(risk_signals_by_issuer)
        if set(signal_rows) - candidate_ids or set(risk_rows) - candidate_ids:
            raise ValueError("scoring inputs contain issuer IDs absent from SEC pipeline")
        issuer_map = {issuer.issuer_id: issuer for issuer in batch.issuers}
        intelligence_cards = {}
        for issuer_id in sorted(set(signal_rows) | set(risk_rows)):
            signals = signal_rows.get(issuer_id, ())
            risk_signals = risk_rows.get(issuer_id, ())
            if not isinstance(signals, (tuple, list)) or not isinstance(risk_signals, (tuple, list)):
                raise TypeError("scoring inputs must be sequences of validated Signal records")
            if any(not isinstance(item, Signal) for item in (*signals, *risk_signals)):
                raise TypeError("scoring inputs must contain validated Signal records")
            if any(item.as_of != as_of for item in (*signals, *risk_signals)):
                raise ValueError("every scoring signal date must match the report date")
            if any(
                not item.evidence
                or any(not evidence.url.startswith("https://") for evidence in item.evidence)
                for item in (*signals, *risk_signals)
            ):
                raise ValueError("every scored signal requires at least one HTTPS evidence reference")
            issuer = issuer_map[issuer_id]
            primary = [listing for listing in issuer.listings if listing.is_primary]
            ticker = primary[0].ticker if len(primary) == 1 else "NOT_AVAILABLE"
            intelligence_cards[issuer_id] = build_intelligence_card(
                issuer_id, ticker, as_of, list(signals), list(risk_signals)
            )
    report = build_sec_biotech_report(
        result, as_of, clinical, intelligence_cards=intelligence_cards,
        dilution_instruments=dilution_instruments, basic_shares=basic_shares,
    )
    # Restore identity/display metadata from the canonical SEC universe. These
    # fields are descriptive only; they are not used as biotech evidence.
    for candidate in report["candidates"]:
        issuer = issuer_by_id.get(candidate["issuer_id"])
        if issuer is not None:
            candidate["legal_name"] = issuer.legal_name
            candidate["listings"] = [
                {
                    "ticker": listing.ticker,
                    "exchange": listing.exchange,
                    "country": listing.country,
                    "currency": listing.currency,
                    "security_type": listing.security_type,
                    "is_primary": listing.is_primary,
                }
                for listing in issuer.listings
            ]
            # Display a ticker only when the SEC universe identifies exactly one
            # primary listing. Never choose an arbitrary ADR or secondary class.
            primary_listings = [
                listing for listing in issuer.listings if listing.is_primary
            ]
            candidate["ticker"] = (
                primary_listings[0].ticker
                if len(primary_listings) == 1
                else "NOT_AVAILABLE"
            )
    json_path, markdown_path = write_scan_report(report, output_dir)
    return report, json_path, markdown_path


def write_sec_universe_failure_report(as_of: str, output_dir: str | Path, error: Exception):
    """Persist an explicit failed-intake report when SEC universe retrieval fails."""
    report = build_scan_report(
        as_of=as_of,
        candidates=(),
        source_status={
            "SEC": "FAILED",
            "SEC_SUBMISSIONS_DISCOVERY": "FAILED",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
            "CLINICALTRIALS_GOV": "NOT_ATTEMPTED",
        },
        warnings=(
            f"SEC issuer universe unavailable ({type(error).__name__}); no biotech analysis was performed.",
        ),
    )
    return report, *write_scan_report(report, output_dir)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run a read-only V36 US SEC biotech scan and write JSON/Markdown."
    )
    parser.add_argument("--as-of", default=datetime.now(_TZ).date().isoformat())
    parser.add_argument("--output-dir", default="reports/v36-us-biotech")
    parser.add_argument("--max-issuers", type=int, default=None,
                        help="Optional deterministic test/batch bound; report remains PARTIAL.")
    args = parser.parse_args()
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent:
        parser.error("SEC_USER_AGENT must identify the application and a monitored contact email")

    try:
        batch = SecEdgarAdapter(user_agent=user_agent).fetch_issuers()
    except Exception as exc:
        # Keep a dated, machine-readable failure artifact for scheduled reporting.
        # Only the exception class is recorded; response bodies and credentials
        # are never copied into logs or report output.
        report, json_path, markdown_path = write_sec_universe_failure_report(
            args.as_of, args.output_dir, exc
        )
        print(
            f"V36 SEC biotech report: status={report['status']} "
            f"candidates={report['candidate_count']} "
            f"json={json_path} markdown={markdown_path}"
        )
        return 2

    report, json_path, markdown_path = run_scan(
        batch,
        SecSubmissionsClient(user_agent=user_agent),
        SecCompanyFactsClient(user_agent=user_agent),
        ClinicalTrialsClient(),
        args.as_of,
        args.output_dir,
        args.max_issuers,
    )
    print(
        f"V36 SEC biotech report: status={report['status']} "
        f"candidates={report['candidate_count']} "
        f"json={json_path} markdown={markdown_path}"
    )
    return 0 if report["status"] in {"ANALYSIS_GENERATED", "NO_CANDIDATES"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
