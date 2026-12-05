"""Universe-level V36 research pipeline.

This is an isolated, deterministic orchestration layer. It consumes normalized,
source-backed records; it does not pretend to discover global issuers by itself.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
from typing import Any

from v36.classification import SectorSignal
from v36.dilution import DilutionInstrument, calculate_dilution
from v36.financials import CashRunwayInput, calculate_cash_runway
from v36.profile import EvidenceItem, IssuerResearchProfile, build_issuer_profile
from v36.trials import IssuerTrialProfile, TrialSponsorRecord, link_trial_sponsors


def _profile_dict(profile: IssuerResearchProfile) -> dict[str, Any]:
    return {
        "issuer_id": profile.issuer_id,
        "legal_name": profile.legal_name,
        "classification": {
            "category": profile.classification.category,
            "confidence_band": profile.classification.confidence_band,
            "rationale": profile.classification.rationale,
            "accepted_signal_count": len(profile.classification.accepted_signals),
            "rejected_signal_count": len(profile.classification.rejected_signals),
        },
        "trial_candidates": [asdict(x) for x in profile.trial_candidates],
        "evidence": [asdict(x) for x in profile.evidence],
        "coverage": round(profile.coverage, 4),
        "evidence_confidence": round(profile.evidence_confidence, 4),
        "research_readiness": profile.research_readiness,
        "warnings": list(profile.warnings),
    }


def run_universe_scan(payload: dict[str, Any], as_of: date) -> dict[str, Any]:
    """Build profiles for an issuer universe and link trials globally.

    Required input keys: issuers, trials. Each issuer contains issuer_id,
    legal_name, optional verified_aliases, sector_signals, evidence and
    optional basic_shares/dilution_instruments. This function intentionally
    requires pre-normalized identity and evidence; it does not infer either.
    """
    raw_issuers = payload.get("issuers")
    raw_trials = payload.get("trials", [])
    if not isinstance(raw_issuers, list) or not raw_issuers:
        raise ValueError("input must contain a non-empty issuers array")
    if not isinstance(raw_trials, list):
        raise ValueError("trials must be an array")

    issuers: list[IssuerTrialProfile] = []
    by_id: dict[str, dict[str, Any]] = {}
    for raw in raw_issuers:
        if not isinstance(raw, dict):
            raise ValueError("each issuer must be an object")
        issuer_id = str(raw.get("issuer_id") or "").strip()
        legal_name = str(raw.get("legal_name") or "").strip()
        if not issuer_id or not legal_name:
            raise ValueError("every issuer requires issuer_id and legal_name")
        if issuer_id in by_id:
            raise ValueError(f"duplicate issuer_id: {issuer_id}")
        aliases = raw.get("verified_aliases", [])
        if not isinstance(aliases, list):
            raise ValueError(f"verified_aliases must be an array for {issuer_id}")
        issuer = IssuerTrialProfile(issuer_id, legal_name, tuple(str(x) for x in aliases))
        issuers.append(issuer)
        by_id[issuer_id] = raw

    trials: list[TrialSponsorRecord] = []
    for raw in raw_trials:
        if not isinstance(raw, dict):
            raise ValueError("each trial must be an object")
        trials.append(TrialSponsorRecord(
            nct_id=str(raw.get("nct_id") or ""),
            title=str(raw.get("title") or ""),
            sponsor_name=str(raw.get("sponsor_name") or ""),
            source_url=str(raw.get("source_url") or ""),
        ))

    # Crucial: resolve sponsor candidates against the complete issuer universe,
    # so collisions across issuers become AMBIGUOUS rather than false assignments.
    global_trial_links = link_trial_sponsors(issuers, trials)
    links_by_issuer: dict[str, list[Any]] = defaultdict(list)
    for link in global_trial_links:
        if link.issuer_id:
            links_by_issuer[link.issuer_id].append(link)

    profiles: list[IssuerResearchProfile] = []
    dilution_by_issuer: dict[str, dict[str, Any]] = {}
    cash_runway_by_issuer: dict[str, dict[str, Any]] = {}
    for issuer in issuers:
        raw = by_id[issuer.issuer_id]
        sector_raw = raw.get("sector_signals", [])
        evidence_raw = raw.get("evidence", [])
        if not isinstance(sector_raw, list) or not isinstance(evidence_raw, list):
            raise ValueError(f"sector_signals and evidence must be arrays for {issuer.issuer_id}")
        sectors = [SectorSignal(**x) for x in sector_raw]
        evidence = [EvidenceItem(**x) for x in evidence_raw]
        # Build base profile without trials, then attach universe-level candidates.
        base = build_issuer_profile(issuer, sectors, [], evidence)
        links = tuple(links_by_issuer.get(issuer.issuer_id, []))
        warnings = list(base.warnings)
        if links:
            warnings.append("CLINICAL_SPONSOR_MATCH_REQUIRES_MANUAL_REVIEW")
        profiles.append(IssuerResearchProfile(
            issuer_id=base.issuer_id,
            legal_name=base.legal_name,
            classification=base.classification,
            trial_candidates=links,
            evidence=base.evidence,
            coverage=base.coverage,
            evidence_confidence=base.evidence_confidence,
            research_readiness=base.research_readiness,
            warnings=tuple(dict.fromkeys(warnings)),
        ))

        if "cash_runway" in raw:
            cash_raw = raw["cash_runway"]
            if not isinstance(cash_raw, dict):
                raise ValueError(f"cash_runway must be an object for {issuer.issuer_id}")
            cash_values = dict(cash_raw)
            cash_date = cash_values.get("cash_as_of")
            if isinstance(cash_date, str):
                cash_values["cash_as_of"] = date.fromisoformat(cash_date)
            runway_input = CashRunwayInput(**cash_values)
            runway = calculate_cash_runway(runway_input, as_of)
            cash_runway_by_issuer[issuer.issuer_id] = asdict(runway)

        if "basic_shares" in raw:
            instruments_raw = raw.get("dilution_instruments", [])
            if not isinstance(instruments_raw, list):
                raise ValueError(f"dilution_instruments must be an array for {issuer.issuer_id}")
            instruments = []
            for item in instruments_raw:
                values = dict(item)
                expiry = values.get("expiration_date")
                if expiry:
                    values["expiration_date"] = date.fromisoformat(expiry)
                instruments.append(DilutionInstrument(**values))
            dilution = calculate_dilution(int(raw["basic_shares"]), instruments, as_of)
            dilution_by_issuer[issuer.issuer_id] = {
                "basic_shares": dilution.basic_shares,
                "known_incremental_shares": dilution.known_incremental_shares,
                "fully_diluted_shares": dilution.fully_diluted_shares,
                "unresolved_instruments": list(dilution.unresolved_instruments),
                "excluded_expired_instruments": list(dilution.excluded_expired_instruments),
                "duplicate_instrument_ids": list(dilution.duplicate_instrument_ids),
                "complete": dilution.complete,
            }

    readiness_counts: dict[str, int] = defaultdict(int)
    for profile in profiles:
        readiness_counts[profile.research_readiness] += 1
    trial_counts: dict[str, int] = defaultdict(int)
    for link in global_trial_links:
        trial_counts[link.match_status] += 1

    return {
        "schema_version": "v36-universe-scan-1",
        "as_of": as_of.isoformat(),
        "issuer_count": len(profiles),
        "trial_record_count": len(global_trial_links),
        "readiness_counts": dict(sorted(readiness_counts.items())),
        "trial_link_status_counts": dict(sorted(trial_counts.items())),
        "profiles": [_profile_dict(x) for x in profiles],
        "dilution": dilution_by_issuer,
        "cash_runway": cash_runway_by_issuer,
        "unassigned_or_ambiguous_trials": [
            asdict(x) for x in global_trial_links if x.issuer_id is None
        ],
    }


def scan_file(input_path: str, output_path: str, as_of: date) -> dict[str, Any]:
    payload = json.loads(Path(input_path).read_text(encoding="utf-8"))
    report = run_universe_scan(payload, as_of)
    Path(output_path).write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report
