"""Bounded global ClinicalTrials.gov enrichment for a discovered issuer universe.

Sponsor-name matches are review leads only. This stage never confirms legal ownership,
subsidiary relationships, trial sponsorship, or biotech classification.
"""
from __future__ import annotations

from dataclasses import dataclass
from .clinical_trials import (
    ClinicalStudyLead,
    SponsorMatch,
    deduplicate_clinical_studies,
    match_trial_to_issuer_names,
)
from .issuers import Issuer


@dataclass(frozen=True)
class ClinicalIssuerCoverage:
    issuer_id: str
    state: str
    studies_found: int
    sponsor_match_leads: int
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClinicalTrialsEnrichment:
    studies: tuple[ClinicalStudyLead, ...]
    sponsor_matches: tuple[SponsorMatch, ...]
    coverage: tuple[ClinicalIssuerCoverage, ...]
    conflicted_study_ids: tuple[str, ...]
    errors: tuple[str, ...]


def enrich_issuers_with_clinical_trials(
    issuers: tuple[Issuer, ...],
    client,
    max_issuers: int | None = None,
    page_size: int = 1000,
    max_pages_per_query: int = 20,
    max_queries_per_issuer: int = 10,
) -> ClinicalTrialsEnrichment:
    """Search issuer legal names/aliases with deterministic bounds and fault isolation."""
    if max_issuers is not None and (
        not isinstance(max_issuers, int) or isinstance(max_issuers, bool) or max_issuers <= 0
    ):
        raise ValueError("max_issuers must be a positive integer when supplied")
    if not isinstance(page_size, int) or isinstance(page_size, bool) or not 1 <= page_size <= 1000:
        raise ValueError("page_size must be between 1 and 1000")
    if not isinstance(max_pages_per_query, int) or isinstance(max_pages_per_query, bool) or max_pages_per_query <= 0:
        raise ValueError("max_pages_per_query must be a positive integer")
    if not isinstance(max_queries_per_issuer, int) or isinstance(max_queries_per_issuer, bool) or not 1 <= max_queries_per_issuer <= 50:
        raise ValueError("max_queries_per_issuer must be between 1 and 50")
    if not isinstance(issuers, (tuple, list)):
        raise TypeError("issuers must be a tuple or list of Issuer records")
    if any(not isinstance(issuer, Issuer) for issuer in issuers):
        raise TypeError("every clinical enrichment issuer must be an Issuer")
    if len({issuer.issuer_id for issuer in issuers}) != len(issuers):
        raise ValueError("issuer IDs must be unique within a clinical enrichment batch")
    if not callable(getattr(client, "search_issuer", None)):
        raise ValueError("client must provide search_issuer")

    ordered = tuple(sorted(issuers, key=lambda item: item.issuer_id))
    selected = ordered if max_issuers is None else ordered[:max_issuers]
    skipped = ordered[len(selected):]
    all_studies: list[ClinicalStudyLead] = []
    study_issuers: dict[str, set[str]] = {}
    raw_matches: list[SponsorMatch] = []
    coverage: list[ClinicalIssuerCoverage] = []
    errors: list[str] = []

    for issuer in selected:
        try:
            studies, warnings, conflicted = client.search_issuer(
                issuer,
                page_size=page_size,
                max_pages_per_query=max_pages_per_query,
                max_queries=max_queries_per_issuer,
            )
            if not isinstance(studies, (tuple, list)):
                raise TypeError("client studies result must be a tuple or list")
            if any(not isinstance(study, ClinicalStudyLead) for study in studies):
                raise TypeError("client studies result must contain ClinicalStudyLead records")
            if not isinstance(warnings, (tuple, list)) or any(not isinstance(item, str) for item in warnings):
                raise TypeError("client warnings result must be a collection of strings")
            if not isinstance(conflicted, (tuple, list, set)) or any(
                not isinstance(item, str) or not item.strip() for item in conflicted
            ):
                raise TypeError("client conflicted IDs must be a collection of non-empty strings")
            conflicted_ids = set(conflicted)
            eligible = tuple(study for study in studies if study.nct_id not in conflicted_ids)
            matches = tuple(
                match_trial_to_issuer_names(issuer, study)
                for study in eligible
            )
            matches = tuple(match for match in matches if match.status != "NO_MATCH")
            all_studies.extend(eligible)
            for study in eligible:
                study_issuers.setdefault(study.nct_id, set()).add(issuer.issuer_id)
            raw_matches.extend(matches)
            issuer_warnings = tuple(warnings)
            if conflicted_ids:
                issuer_warnings += (
                    f"{len(conflicted_ids)} conflicting study record(s) were quarantined",
                )
            coverage.append(ClinicalIssuerCoverage(
                issuer.issuer_id,
                "PARTIAL" if issuer_warnings else "SUCCESS",
                len(eligible),
                len(matches),
                issuer_warnings,
            ))
        except Exception as exc:
            message = f"{issuer.issuer_id}: clinical enrichment unavailable ({type(exc).__name__})"
            errors.append(message)
            coverage.append(ClinicalIssuerCoverage(
                issuer.issuer_id, "FAILED", 0, 0, (message,)
            ))

    studies, global_warnings, conflicted = deduplicate_clinical_studies(tuple(all_studies))
    conflicted_set = set(conflicted)
    matches_by_key = {}
    conflicted_match_keys = set()
    for match in raw_matches:
        if match.nct_id in conflicted_set:
            continue
        key = (match.issuer_id, match.nct_id)
        if key in conflicted_match_keys:
            continue
        previous = matches_by_key.get(key)
        if previous is not None and previous != match:
            matches_by_key.pop(key, None)
            conflicted_match_keys.add(key)
            # Once conflicting attribution is observed, later repeats must not
            # reintroduce a result for the same issuer/study pair.
            continue
        matches_by_key[key] = match

    # A study ID that conflicts across issuer queries is quarantined globally.
    # Reflect that loss of confidence in every affected issuer's coverage row;
    # otherwise those rows would misleadingly remain SUCCESS.
    if conflicted_set:
        affected_issuers = {
            issuer_id
            for nct_id in conflicted_set
            for issuer_id in study_issuers.get(nct_id, set())
        }
        revised_coverage = []
        for row in coverage:
            if row.issuer_id in affected_issuers and row.state == "SUCCESS":
                revised_coverage.append(ClinicalIssuerCoverage(
                    row.issuer_id,
                    "PARTIAL",
                    row.studies_found,
                    row.sponsor_match_leads,
                    row.warnings + (
                        "One or more study IDs conflicted across issuer queries and were quarantined",
                    ),
                ))
            else:
                revised_coverage.append(row)
        coverage = revised_coverage

    for issuer in skipped:
        coverage.append(ClinicalIssuerCoverage(
            issuer.issuer_id, "NOT_RUN", 0, 0,
            ("Issuer was outside the configured max_issuers batch limit",),
        ))

    errors.extend(global_warnings)
    return ClinicalTrialsEnrichment(
        tuple(studies),
        tuple(matches_by_key[key] for key in sorted(matches_by_key)),
        tuple(sorted(coverage, key=lambda item: item.issuer_id)),
        tuple(sorted(conflicted)),
        tuple(errors),
    )
