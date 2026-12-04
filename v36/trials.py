"""Conservative ClinicalTrials.gov sponsor-to-issuer candidate linking.

A sponsor name match is discovery evidence only. It never proves legal ownership,
subsidiary control, licensing, or asset rights; every candidate remains reviewable.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable


LEGAL_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "limited",
    "ltd", "plc", "llc", "lp", "ag", "sa", "nv", "bv", "gmbh", "kg",
    "pte", "pty", "se", "ab", "oy", "asa", "sarl", "sas",
}


def normalize_name(value: str | None) -> str:
    """Normalize punctuation/case and remove common terminal legal suffixes."""
    if not value:
        return ""
    tokens = re.findall(r"[a-z0-9]+", value.casefold())
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


@dataclass(frozen=True)
class IssuerTrialProfile:
    issuer_id: str
    legal_name: str
    verified_aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrialSponsorRecord:
    nct_id: str
    title: str
    sponsor_name: str
    source_url: str


@dataclass(frozen=True)
class TrialLinkCandidate:
    issuer_id: str | None
    nct_id: str
    trial_title: str
    sponsor_name: str
    match_status: str
    match_basis: str
    source_url: str
    review_required: bool = True


def link_trial_sponsors(
    issuers: Iterable[IssuerTrialProfile],
    trials: Iterable[TrialSponsorRecord],
) -> list[TrialLinkCandidate]:
    """Return candidate links; exact names and aliases still require review.

    Ambiguous matches across multiple issuers are explicitly marked AMBIGUOUS.
    Fuzzy matching is intentionally excluded to avoid false asset attribution.
    """
    profiles = list(issuers)
    index: dict[str, set[str]] = {}
    for issuer in profiles:
        if not issuer.issuer_id.strip() or not issuer.legal_name.strip():
            continue
        names = (issuer.legal_name, *issuer.verified_aliases)
        for name in names:
            normalized = normalize_name(name)
            if normalized:
                index.setdefault(normalized, set()).add(issuer.issuer_id)

    results = []
    for trial in trials:
        sponsor = normalize_name(trial.sponsor_name)
        matches = index.get(sponsor, set()) if sponsor else set()
        if not trial.nct_id.startswith("NCT") or not trial.source_url.startswith("https://"):
            status, basis, issuer_id = "INVALID_SOURCE_RECORD", "invalid NCT identifier or source URL", None
        elif not sponsor:
            status, basis, issuer_id = "UNKNOWN", "sponsor name is missing", None
        elif len(matches) > 1:
            status, basis, issuer_id = "AMBIGUOUS", "normalized sponsor maps to multiple issuers", None
        elif len(matches) == 1:
            issuer_id = next(iter(matches))
            status, basis = "NAME_MATCH_REVIEW", "normalized legal name or explicitly supplied alias"
        else:
            issuer_id = None
            status, basis = "NO_MATCH", "no exact normalized legal-name or alias match"
        results.append(TrialLinkCandidate(
            issuer_id=issuer_id,
            nct_id=trial.nct_id,
            trial_title=trial.title,
            sponsor_name=trial.sponsor_name,
            match_status=status,
            match_basis=basis,
            source_url=trial.source_url,
        ))
    return results
