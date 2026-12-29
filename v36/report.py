"""Deterministic, evidence-preserving V36 SEC biotech scan report primitives.

This module deliberately does not discover issuers or manufacture scores. It serializes
only candidate facts supplied by the upstream, evidence-aware pipeline and labels
missing analysis explicitly.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from math import isfinite
from urllib.parse import urlparse
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


def _json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "__dataclass_fields__"):
        from dataclasses import asdict
        return _json_value(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"Unsupported report value: {type(value).__name__}")


def _bounded_number(value: Any, name: str, maximum: float) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number or None")
    if not 0 <= value <= maximum:
        raise ValueError(f"{name} must be between 0 and {maximum}")


def build_scan_report(
    as_of: str,
    candidates: Sequence[Mapping[str, Any]],
    source_status: Mapping[str, str],
    warnings: Sequence[str] = (),
) -> dict[str, Any]:
    """Build a reproducible report envelope without filling unknown values.

    Candidate records must originate from the upstream evidence/profile/scoring
    pipeline. Empty or failed source sets remain explicit and are never called a
    successful biotech scan.
    """
    try:
        parsed = date.fromisoformat(as_of)
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of must be a canonical ISO date") from exc
    if parsed.isoformat() != as_of:
        raise ValueError("as_of must be a canonical ISO date")
    if not isinstance(candidates, (tuple, list)):
        raise TypeError("candidates must be a sequence")
    if not isinstance(source_status, Mapping):
        raise TypeError("source_status must be a mapping")
    if any(not isinstance(key, str) or not key.strip() or not isinstance(value, str) or not value.strip()
           for key, value in source_status.items()):
        raise ValueError("source status keys and values must be non-empty strings")
    if any(not isinstance(item, str) or not item.strip() for item in warnings):
        raise ValueError("warnings must contain non-empty strings")

    rows = []
    seen = set()
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            raise TypeError("each candidate must be a mapping")
        issuer_id = candidate.get("issuer_id")
        if not isinstance(issuer_id, str) or not issuer_id.strip():
            raise ValueError("each candidate requires a canonical issuer_id")
        if issuer_id in seen:
            raise ValueError("candidate issuer_id values must be unique")
        seen.add(issuer_id)
        for field in ("opportunity_score", "risk_score"):
            _bounded_number(candidate.get(field), field, 100)
        for field in ("evidence_confidence", "data_coverage"):
            _bounded_number(candidate.get(field), field, 1)
        source_urls = candidate.get("source_urls", [])
        if not isinstance(source_urls, (tuple, list)) or any(
            not isinstance(url, str)
            or urlparse(url).scheme != "https"
            or not urlparse(url).hostname
            or urlparse(url).username is not None
            or urlparse(url).password is not None
            for url in source_urls
        ):
            raise ValueError("source_urls must contain absolute HTTPS links without embedded credentials")
        rows.append(_json_value(candidate))

    rows.sort(key=lambda item: item["issuer_id"])
    incomplete_candidates = any(
        item.get("opportunity_score") is None
        or item.get("risk_score") is None
        or item.get("evidence_confidence") is None
        or item.get("data_coverage") is None
        for item in rows
    )
    statuses = sorted(set(source_status.values()))
    failed_sources = sorted(key for key, value in source_status.items()
                             if value.upper() in {"FAILED", "ERROR", "UNAVAILABLE"})
    if not rows:
        # An empty candidate list is only clean when every declared source completed.
        # Failed or partial intake must not look like a negative biotech finding.
        # With no evidence-qualified issuers, optional downstream enrichments
        # (for example ClinicalTrials.gov) are not applicable. A clean negative
        # result requires the aggregate SEC intake/enrichment to have completed.
        sec_status = next(
            (value.upper() for key, value in source_status.items() if key.casefold() == "sec"),
            None,
        )
        sec_incomplete = sec_status not in {"SUCCESS", "COMPLETE"}
        status = "PARTIAL_ANALYSIS" if sec_incomplete or warnings else "NO_CANDIDATES"
    elif (failed_sources
          or any(value.upper() not in {"SUCCESS", "COMPLETE"} for value in statuses)
          or warnings or incomplete_candidates):
        status = "PARTIAL_ANALYSIS"
    else:
        evidence_complete = all(
            bool(item.get("source_urls"))
            and isinstance(item.get("rationale"), str)
            and bool(item.get("rationale").strip())
            for item in rows
        )
        sec_confirmed = any(
            key.casefold() == "sec" and value.upper() in {"SUCCESS", "COMPLETE"}
            for key, value in source_status.items()
        )
        status = "ANALYSIS_GENERATED" if evidence_complete and sec_confirmed else "PARTIAL_ANALYSIS"

    return {
        "scanner_version": "V36",
        "report_type": "US_SEC_BIOTECH_ANALYSIS",
        "as_of": as_of,
        "status": status,
        "candidate_count": len(rows),
        "source_status": dict(sorted(source_status.items())),
        "failed_sources": failed_sources,
        "candidates": rows,
        "warnings": list(warnings),
        "limitations": [
            "Scores are component outputs, not investment advice or return guarantees.",
            "Missing financial, clinical or instrument data remain unavailable; no values are imputed.",
            "ClinicalTrials.gov sponsor-name similarity is a review lead, not proof of sponsorship.",
        ],
    }


def render_markdown(report: Mapping[str, Any]) -> str:
    """Render a concise human-readable report from the exact JSON report payload."""
    lines = [
        f"# V36 US SEC biotech scan — {report['as_of']}",
        "",
        f"**Status:** {report['status']}  ",
        f"**SEC review leads (not confirmed biotech companies):** {report['review_lead_count'] if report.get('review_lead_count') is not None else report['candidate_count']}",
        f"**Leads with biotech-specific SEC evidence:** {report.get('biotech_specific_evidence_lead_count', 'UNKNOWN')}",
        f"**Industry-code-only review leads:** {report.get('industry_only_review_lead_count', 'UNKNOWN')}",
        "",
        "> Review leads are a research queue. Industry classification alone is not proof of biotech activity; do not interpret the total as a count of verified biotech companies.",
        "",
    ]
    analysis_counts = report.get("analysis_counts")
    if isinstance(analysis_counts, Mapping):
        lines.extend([
            "## Analysis coverage",
            "",
            f"- Opportunity scores available: {analysis_counts.get('opportunity_score_available', 'UNKNOWN')}",
            f"- Risk scores available: {analysis_counts.get('risk_score_available', 'UNKNOWN')}",
            f"- Evidence-confidence values available: {analysis_counts.get('evidence_confidence_available', 'UNKNOWN')}",
            f"- Validated intelligence cards: {analysis_counts.get('validated_intelligence_cards', 'UNKNOWN')}",
            f"- Incomplete signal cards: {analysis_counts.get('incomplete_signal_cards', 'UNKNOWN')}",
            f"- Candidates without a validated signal card: {analysis_counts.get('without_validated_signal_card', 'UNKNOWN')}",
            f"- Candidates with clinical-trial review leads: {analysis_counts.get('candidates_with_clinical_trial_review_leads', 'UNKNOWN')}",
            f"- Clinical-trial review leads: {analysis_counts.get('clinical_trial_review_lead_count', 'UNKNOWN')}",
            "",
        ])
        for label, key in (
            ("Cash-runway statuses", "cash_runway_status_counts"),
            ("Dilution statuses", "dilution_status_counts"),
            ("Score statuses", "score_status_counts"),
        ):
            counts = analysis_counts.get(key)
            if isinstance(counts, Mapping):
                lines.append(f"- {label}: " + (
                    ", ".join(f"{status}={count}" for status, count in sorted(counts.items()))
                    or "NONE"
                ))
        lines.append("")
    lines.extend(["## Source coverage", ""])
    if report["source_status"]:
        lines.extend(f"- {name}: {status}" for name, status in report["source_status"].items())
    else:
        lines.append("- No source status supplied")
    lines.extend(["", "## Candidates", ""])
    if not report["candidates"]:
        lines.append("No evidence-qualified candidates were produced. This is not a successful biotech scan.")
    else:
        for candidate in report["candidates"]:
            lines.extend([
                f"### {candidate.get('legal_name') or candidate['issuer_id']}",
                f"- Issuer: {candidate['issuer_id']}",
                f"- Ticker: {candidate.get('ticker') or 'NOT_AVAILABLE'}",
                f"- Opportunity: {candidate.get('opportunity_score') if candidate.get('opportunity_score') is not None else 'UNKNOWN'}",
                f"- Risk: {candidate.get('risk_score') if candidate.get('risk_score') is not None else 'UNKNOWN'}",
                f"- Evidence confidence: {candidate.get('evidence_confidence') if candidate.get('evidence_confidence') is not None else 'UNKNOWN'}",
                f"- Data coverage: {candidate.get('data_coverage') if candidate.get('data_coverage') is not None else 'UNKNOWN'}",
                f"- Rationale: {candidate.get('rationale') or 'NOT_AVAILABLE'}",
                f"- Evidence: {', '.join(candidate.get('source_urls', [])) or 'NOT_AVAILABLE'}",
            ])
            completeness = candidate.get("analysis_completeness")
            if isinstance(completeness, Mapping):
                lines.append("- Analysis completeness: " + ", ".join(
                    f"{key}={value}" for key, value in sorted(completeness.items())
                ))
            cash = candidate.get("cash_runway")
            if isinstance(cash, Mapping):
                cash_status = cash.get("status", "UNKNOWN")
                cash_months = cash.get("runway_months")
                cash_period = cash.get("cash_period_end", "UNKNOWN")
                lines.append(
                    f"- Cash runway: status={cash_status}; months={cash_months if cash_months is not None else 'UNKNOWN'}; cash period end={cash_period}"
                )
                if cash.get("reason"):
                    lines.append(f"- Cash runway limitation: {cash['reason']}")
            else:
                lines.append("- Cash runway: UNKNOWN")
            dilution = candidate.get("dilution")
            if isinstance(dilution, Mapping):
                dilution_status = dilution.get("status", "UNKNOWN")
                summary = dilution.get("summary")
                lines.append(f"- Dilution reconciliation: {dilution_status}")
                if isinstance(summary, Mapping):
                    for key in ("known_underlying_shares", "fully_diluted_shares", "basic_shares"):
                        if key in summary:
                            value = summary.get(key)
                            lines.append(f"- Dilution {key}: {value if value is not None else 'UNKNOWN'}")
                    limitations = summary.get("limitations", ())
                    if isinstance(limitations, (tuple, list)):
                        lines.extend(f"- Dilution limitation: {item}" for item in limitations)
            else:
                lines.append("- Dilution reconciliation: UNKNOWN")
            fda_status = candidate.get("fda_catalyst_status", "UNKNOWN")
            fda_catalysts = candidate.get("fda_catalysts", ())
            lines.append(f"- FDA catalyst assessment: {fda_status}")
            if isinstance(fda_catalysts, (tuple, list)) and fda_catalysts:
                for catalyst in fda_catalysts:
                    if isinstance(catalyst, Mapping):
                        lines.append(
                            f"- FDA catalyst: {catalyst.get('name') or catalyst.get('title') or 'NOT_AVAILABLE'}; date={catalyst.get('date') or 'UNKNOWN'}; source={catalyst.get('source_url') or 'NOT_AVAILABLE'}"
                        )
            elif fda_status not in {"SUCCESS", "COMPLETE", "ASSESSED"}:
                lines.append("- FDA catalysts: NOT_ASSESSED (no validated FDA source result)")
            trials = candidate.get("clinical_trials", ())
            if isinstance(trials, (tuple, list)) and trials:
                lines.append("- ClinicalTrials.gov review leads:")
                for trial in trials:
                    if not isinstance(trial, Mapping):
                        continue
                    lines.append(
                        f"  - {trial.get('nct_id', 'UNKNOWN')}: {trial.get('title', 'NOT_AVAILABLE')}; phase={', '.join(trial.get('phase', ())) or 'UNKNOWN'}; status={trial.get('overall_status', 'UNKNOWN')}; primary completion={trial.get('primary_completion_date') or 'UNKNOWN'}; sponsor attribution={trial.get('sponsor_attribution', 'REVIEW_ONLY_NOT_CONFIRMED')}; source={trial.get('source_url', 'NOT_AVAILABLE')}"
                    )
                    if trial.get("warning"):
                        lines.append(f"    - Review warning: {trial['warning']}")
            else:
                lines.append("- ClinicalTrials.gov review leads: NONE_RECORDED")
            financing_leads = candidate.get("financing_review_leads", ())
            if isinstance(financing_leads, (tuple, list)) and financing_leads:
                lines.append("- SEC financing filing review leads:")
                for lead in financing_leads:
                    if isinstance(lead, Mapping):
                        lines.append(
                            f"  - {lead.get('form', 'UNKNOWN')} {lead.get('filing_date', 'UNKNOWN')}: {lead.get('category', 'UNKNOWN')} / {lead.get('priority', 'UNKNOWN')}; source={lead.get('source_url', 'NOT_AVAILABLE')}"
                        )
            instrument_leads = candidate.get("instrument_document_review_leads", ())
            if isinstance(instrument_leads, (tuple, list)) and instrument_leads:
                lines.append(
                    f"- SEC instrument document review leads: {len(instrument_leads)} "
                    "(review only; not reconciled as outstanding instruments)"
                )
                for lead in instrument_leads[:5]:
                    if not isinstance(lead, Mapping):
                        continue
                    lines.append(
                        f"  - {lead.get('instrument_type', 'UNKNOWN')} "
                        f"{lead.get('filing_form', 'UNKNOWN')} {lead.get('filing_date', 'UNKNOWN')}: "
                        f"{lead.get('status', 'UNKNOWN')}; source={lead.get('source_url', 'NOT_AVAILABLE')}"
                    )
                    if lead.get("excerpt"):
                        lines.append(f"    - Filing excerpt: {lead['excerpt']}")
                if len(instrument_leads) > 5:
                    lines.append(
                        f"  - {len(instrument_leads) - 5} additional review lead(s) retained in JSON"
                    )
            else:
                lines.append("- SEC instrument document review leads: NONE_RECORDED")
            lines.append("")
    if report["warnings"] or report["limitations"]:
        lines.extend(["## Warnings and limitations", ""])
        lines.extend(f"- {item}" for item in report["warnings"])
        lines.extend(f"- {item}" for item in report["limitations"])
    return "\n".join(lines).rstrip() + "\n"


def write_scan_report(report: Mapping[str, Any], output_dir: str | Path) -> tuple[Path, Path]:
    """Write date-stamped JSON and Markdown artifacts from one immutable payload."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    day = str(report["as_of"])
    json_path = directory / f"v36_us_sec_biotech_{day}.json"
    markdown_path = directory / f"v36_us_sec_biotech_{day}.md"
    json_path.write_text(json.dumps(_json_value(report), indent=2, sort_keys=True, allow_nan=False) + "\n",
                         encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path
