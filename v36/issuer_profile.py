"""Unified, evidence-first issuer profile assembly; does not create missing facts."""
from __future__ import annotations
from dataclasses import dataclass, replace
from datetime import date
from .biotech_candidates import BiotechCandidateAssessment
from .clinical_trials import ClinicalStudyLead,SponsorMatch
from .coverage import SourceCoverage
from .sec_financial_history import SecRunwayEstimate
from .sec_debt import DebtPosition
from .sec_share_count import ShareCountPosition
from .dilution import DilutionSummary
from .models import FinancialFact
from .fx import FxRate,FxConversion,convert_financial_facts
from .financial_reconciliation import FinancialFactResolution

@dataclass(frozen=True)
class ClinicalTrialLink:
    study: ClinicalStudyLead
    sponsor_match: SponsorMatch

    def __post_init__(self):
        if not isinstance(self.study, ClinicalStudyLead):
            raise TypeError("clinical trial link study must be a ClinicalStudyLead")
        if not isinstance(self.sponsor_match, SponsorMatch):
            raise TypeError("clinical trial link sponsor_match must be a SponsorMatch")
        if self.study.nct_id != self.sponsor_match.nct_id:
            raise ValueError("clinical trial link study and sponsor match NCT IDs must agree")


@dataclass(frozen=True)
class IssuerProfile:
    issuer_id: str
    as_of: str
    biotech_assessment: BiotechCandidateAssessment
    clinical_trial_links: tuple[ClinicalTrialLink,...]
    runway: SecRunwayEstimate | None
    debt_position: DebtPosition | None
    share_count_position: ShareCountPosition | None
    dilution_summary: DilutionSummary | None
    source_coverage: tuple[SourceCoverage,...]
    warnings: tuple[str,...]
    reporting_currency: str | None = None
    financial_conversions: tuple[FxConversion,...] = ()
    financial_reconciliations: tuple[FinancialFactResolution,...] = ()

    def __post_init__(self):
        if not isinstance(self.issuer_id, str) or not self.issuer_id.strip():
            raise ValueError("issuer profile requires a non-empty issuer ID")
        try:
            parsed = date.fromisoformat(self.as_of)
        except (TypeError, ValueError) as exc:
            raise ValueError("issuer profile as_of must be a canonical ISO date") from exc
        if parsed.isoformat() != self.as_of:
            raise ValueError("issuer profile as_of must be a canonical ISO date")
        if not isinstance(self.biotech_assessment, BiotechCandidateAssessment):
            raise TypeError("issuer profile requires a BiotechCandidateAssessment")
        if self.biotech_assessment.issuer_id != self.issuer_id:
            raise ValueError("issuer profile biotech assessment issuer mismatch")
        for name, rows, expected_type in (
            ("clinical_trial_links", self.clinical_trial_links, ClinicalTrialLink),
            ("source_coverage", self.source_coverage, SourceCoverage),
            ("financial_conversions", self.financial_conversions, FxConversion),
            ("financial_reconciliations", self.financial_reconciliations, FinancialFactResolution),
        ):
            if not isinstance(rows, tuple) or any(not isinstance(item, expected_type) for item in rows):
                raise TypeError(f"issuer profile {name} must be a tuple of {expected_type.__name__} records")
        study_ids = [item.study.nct_id for item in self.clinical_trial_links]
        if len(study_ids) != len(set(study_ids)):
            raise ValueError("issuer profile clinical trial links must have unique NCT IDs")
        if any(item.sponsor_match.issuer_id != self.issuer_id for item in self.clinical_trial_links):
            raise ValueError("issuer profile clinical sponsor match belongs to another issuer")
        if any(item.issuer_id != self.issuer_id for item in self.financial_reconciliations):
            raise ValueError("issuer profile financial reconciliation belongs to another issuer")
        if not isinstance(self.warnings, tuple) or any(not isinstance(item, str) for item in self.warnings):
            raise TypeError("issuer profile warnings must be a tuple of strings")
        if self.reporting_currency is not None:
            from .currencies import is_iso4217_currency
            if not is_iso4217_currency(self.reporting_currency):
                raise ValueError("issuer profile reporting currency must be a recognized ISO 4217 code")


def build_issuer_profile(issuer_id: str, as_of: str,
                         biotech_assessment: BiotechCandidateAssessment,
                         clinical_studies: tuple[ClinicalStudyLead,...]=(),
                         sponsor_matches: tuple[SponsorMatch,...]=(),
                         runway: SecRunwayEstimate | None=None,
                         debt_position: DebtPosition | None=None,
                         share_count_position: ShareCountPosition | None=None,
                         dilution_summary: DilutionSummary | None=None,
                         source_coverage: tuple[SourceCoverage,...]=(),
                         financial_facts: tuple[FinancialFact,...]=(),
                         fx_rates: tuple[FxRate,...]=(),
                         reporting_currency: str | None=None,
                         financial_reconciliations: tuple[FinancialFactResolution,...]=()) -> IssuerProfile:
    if not isinstance(issuer_id, str) or not issuer_id.strip():
        raise ValueError("issuer ID is required")
    if not isinstance(as_of, str) or not as_of.strip():
        raise ValueError("profile as-of date is required")
    try:
        parsed_as_of = date.fromisoformat(as_of)
    except ValueError as exc:
        raise ValueError("profile as-of date must be an ISO calendar date") from exc
    if parsed_as_of.isoformat() != as_of:
        raise ValueError("profile as-of date must use canonical YYYY-MM-DD format")
    if not isinstance(biotech_assessment, BiotechCandidateAssessment):
        raise TypeError("biotech_assessment must be a BiotechCandidateAssessment")
    if biotech_assessment.issuer_id!=issuer_id:
        raise ValueError("biotech assessment belongs to a different issuer")
    for name, rows, expected_type in (
        ("clinical_studies", clinical_studies, ClinicalStudyLead),
        ("sponsor_matches", sponsor_matches, SponsorMatch),
        ("source_coverage", source_coverage, SourceCoverage),
        ("financial_facts", financial_facts, FinancialFact),
        ("fx_rates", fx_rates, FxRate),
        ("financial_reconciliations", financial_reconciliations, FinancialFactResolution),
    ):
        if not isinstance(rows, (tuple, list)):
            raise TypeError(f"{name} must be a tuple or list")
        if any(not isinstance(item, expected_type) for item in rows):
            raise TypeError(f"{name} must contain {expected_type.__name__} records")
    # Apply the same point-in-time boundary to direct and store-backed callers.
    clinical_studies = tuple(
        study for study in clinical_studies
        if study.retrieved_at.date() <= parsed_as_of
    )
    financial_facts = tuple(
        fact for fact in financial_facts
        if fact.retrieved_at <= parsed_as_of
    )
    fx_rates = tuple(
        rate for rate in fx_rates
        if rate.retrieved_at <= parsed_as_of
    )
    source_coverage = tuple(
        item for item in source_coverage
        if item.retrieved_at is None or item.retrieved_at.date() <= parsed_as_of
    )
    for name, value, expected_type in (
        ("runway", runway, SecRunwayEstimate),
        ("debt_position", debt_position, DebtPosition),
        ("share_count_position", share_count_position, ShareCountPosition),
        ("dilution_summary", dilution_summary, DilutionSummary),
    ):
        if value is not None and not isinstance(value, expected_type):
            raise TypeError(f"{name} must be a {expected_type.__name__} or None")
    if reporting_currency is not None:
        conversions=convert_financial_facts(financial_facts,fx_rates,reporting_currency)
    elif financial_facts or fx_rates:
        raise ValueError("reporting_currency is required when financial facts or FX rates are supplied")
    else:
        conversions=()
    for resolution in financial_reconciliations:
        if resolution.issuer_id != issuer_id:
            raise ValueError("financial reconciliation belongs to a different issuer")
    studies_by_id={}
    conflicted_studies=set()
    warnings=[biotech_assessment.warning] if biotech_assessment.warning else []
    for study in clinical_studies:
        if study.nct_id in conflicted_studies:
            continue
        previous=studies_by_id.get(study.nct_id)
        if previous is not None and replace(study,retrieved_at=previous.retrieved_at)!=previous:
            warnings.append(f"Conflicting ClinicalTrials.gov records for {study.nct_id}; link quarantined")
            studies_by_id.pop(study.nct_id,None)
            conflicted_studies.add(study.nct_id)
            continue
        if study.nct_id not in studies_by_id:
            studies_by_id[study.nct_id]=study
    matches_by_id={}
    conflicted_matches=set()
    for match in sponsor_matches:
        if match.issuer_id!=issuer_id:
            continue
        if match.status in {"NO_MATCH","UNKNOWN"}:
            continue
        if match.nct_id not in studies_by_id or match.nct_id in conflicted_studies:
            warnings.append(f"Sponsor match references missing or conflicting study {match.nct_id}; ignored")
            continue
        if match.nct_id in conflicted_matches:
            continue
        previous=matches_by_id.get(match.nct_id)
        if previous is not None and previous!=match:
            warnings.append(f"Conflicting sponsor match results for {match.nct_id}; link quarantined")
            matches_by_id.pop(match.nct_id,None)
            conflicted_matches.add(match.nct_id)
            continue
        matches_by_id[match.nct_id]=match
    links=tuple(ClinicalTrialLink(studies_by_id[nct],match)
        for nct,match in sorted(matches_by_id.items()) if nct not in conflicted_studies and nct not in conflicted_matches)
    for link in links:
        warnings.append(f"Clinical trial {link.study.nct_id} sponsor attribution is {link.sponsor_match.status}; manual entity verification required")

    for resolution in financial_reconciliations:
        if resolution.status in {"CONFLICTING_VALUES", "INCOMPARABLE", "MULTIPLE_PERIODS", "MISSING"}:
            warnings.append(
                f"Financial fact {resolution.concept} reconciliation status: {resolution.status}"
            )
        elif resolution.status == "SINGLE_SOURCE":
            warnings.append(
                f"Financial fact {resolution.concept} has only one source; independent corroboration is absent"
            )
        elif resolution.status == "CORROBORATED":
            warnings.append(
                f"Financial fact {resolution.concept} is corroborated across sources, not accounting-verified"
            )
        if not resolution.all_observations_verified and resolution.status not in {"MISSING"}:
            warnings.append(
                f"Financial fact {resolution.concept} includes unverified source observations"
            )
    for conversion in conversions:
        if conversion.status not in {"UNCHANGED","CONVERTED_UNVERIFIED"}:
            warnings.append(f"Financial fact {conversion.original_fact.unit} conversion status: {conversion.status}")
        elif conversion.status=="CONVERTED_UNVERIFIED":
            warnings.append("Financial amounts include dated FX conversions; converted values remain unverified")
    for source in source_coverage:
        if source.state in {"FAILED","NOT_CONFIGURED","NOT_RUN"}:
            warnings.append(f"Source {source.source_name} status is {source.state} for {source.market}")
        warnings.extend(source.warnings)
    if runway is not None and runway.status in {"GAPPED_HISTORY","INSUFFICIENT_HISTORY","INCOMPARABLE","INVALID_CASH_BALANCE"}:
        warnings.append(f"Cash runway unavailable or incomparable: {runway.status}")
    if debt_position is not None and debt_position.status not in {"RECONCILED","REPORTED"}:
        warnings.append(f"Debt position requires review: {debt_position.status}")
    if share_count_position is not None and share_count_position.status!="CANDIDATE":
        warnings.append(f"Share-count position requires review: {share_count_position.status}")
    return IssuerProfile(issuer_id,as_of,biotech_assessment,links,runway,debt_position,
        share_count_position,dilution_summary,source_coverage,tuple(dict.fromkeys(warnings)),
        reporting_currency,conversions,financial_reconciliations)



def build_issuer_profile_from_store(
    store,
    issuer_id: str,
    as_of: str,
    biotech_assessment: BiotechCandidateAssessment,
    *,
    clinical_enrichment=None,
    clinical_enrichment_run_id: str | None = None,
    reporting_currency: str | None = None,
    runway: SecRunwayEstimate | None = None,
    debt_position: DebtPosition | None = None,
    share_count_position: ShareCountPosition | None = None,
    dilution_summary: DilutionSummary | None = None,
    source_coverage: tuple[SourceCoverage, ...] = (),
) -> IssuerProfile:
    """Assemble a profile from persisted financial/FX observations and an optional
    typed clinical-enrichment snapshot. Stored observations remain source-faithful.
    """
    from .clinical_enrichment import ClinicalTrialsEnrichment
    from .financial_reconciliation import (
        FinancialFactObservation,
        reconcile_financial_facts,
    )

    try:
        profile_cutoff = date.fromisoformat(as_of)
    except (TypeError, ValueError) as exc:
        raise ValueError("profile as-of date must be a canonical ISO calendar date") from exc
    if profile_cutoff.isoformat() != as_of:
        raise ValueError("profile as-of date must be a canonical ISO calendar date")
    if not callable(getattr(store, "load_financial_facts", None)) or not callable(
        getattr(store, "load_fx_rates", None)
    ):
        raise TypeError("store must provide load_financial_facts and load_fx_rates")

    stored_facts = tuple(
        (concept, fact)
        for concept, fact in store.load_financial_facts(issuer_id)
        if fact.retrieved_at <= profile_cutoff
    )
    financial_facts = tuple(fact for _, fact in stored_facts)
    observations = tuple(
        FinancialFactObservation(issuer_id, concept, fact)
        for concept, fact in stored_facts
    )
    observations_by_concept_period = {}
    for observation in observations:
        key = (observation.concept, observation.fact.period_end)
        observations_by_concept_period.setdefault(key, []).append(observation)
    reconciliations = tuple(
        reconcile_financial_facts(
            tuple(observations_by_concept_period[(concept, period_end)]),
            issuer_id,
            concept,
        )
        for concept, period_end in sorted(observations_by_concept_period)
    )
    target_currency = reporting_currency
    if target_currency is None and financial_facts:
        currencies = {fact.currency for fact in financial_facts}
        if len(currencies) == 1:
            target_currency = next(iter(currencies))
    fx_rates = ()
    if financial_facts and target_currency is not None:
        required_fx_pairs = sorted({
            (fact.currency, target_currency, fact.period_end.isoformat())
            for fact in financial_facts if fact.currency != target_currency
        })
        loaded_rates = []
        for base_currency, quote_currency, effective_date in required_fx_pairs:
            loaded_rates.extend(store.load_fx_rates(
                base_currency, quote_currency, effective_date
            ))
        fx_rates = tuple(
            rate for rate in loaded_rates
            if rate.retrieved_at <= profile_cutoff
        )
    if clinical_enrichment is not None and clinical_enrichment_run_id is not None:
        raise ValueError("supply clinical_enrichment or clinical_enrichment_run_id, not both")
    if clinical_enrichment_run_id is not None and (
        not isinstance(clinical_enrichment_run_id, str)
        or not clinical_enrichment_run_id.strip()
    ):
        raise ValueError("clinical_enrichment_run_id must be a non-empty string")
    if clinical_enrichment_run_id is not None:
        load_enrichment = getattr(store, "load_clinical_enrichment", None)
        if not callable(load_enrichment):
            raise TypeError("store must provide load_clinical_enrichment")
        clinical_enrichment = load_enrichment(clinical_enrichment_run_id)

    clinical_studies = ()
    sponsor_matches = ()
    if clinical_enrichment is not None:
        if not isinstance(clinical_enrichment, ClinicalTrialsEnrichment):
            raise TypeError("clinical_enrichment must be a ClinicalTrialsEnrichment")
        issuer_study_ids = {
            match.nct_id for match in clinical_enrichment.sponsor_matches
            if match.issuer_id == issuer_id
        }
        eligible_studies = tuple(
            study for study in clinical_enrichment.studies
            if study.nct_id in issuer_study_ids
            and study.retrieved_at.date() <= profile_cutoff
        )
        eligible_study_ids = {study.nct_id for study in eligible_studies}
        clinical_studies = eligible_studies
        sponsor_matches = tuple(
            match for match in clinical_enrichment.sponsor_matches
            if match.issuer_id == issuer_id and match.nct_id in eligible_study_ids
        )

    eligible_coverage = tuple(
        item for item in source_coverage
        if item.retrieved_at is None or item.retrieved_at.date() <= profile_cutoff
    )
    return build_issuer_profile(
        issuer_id,
        as_of,
        biotech_assessment,
        clinical_studies=clinical_studies,
        sponsor_matches=sponsor_matches,
        runway=runway,
        debt_position=debt_position,
        share_count_position=share_count_position,
        dilution_summary=dilution_summary,
        source_coverage=eligible_coverage,
        financial_facts=financial_facts,
        fx_rates=fx_rates,
        reporting_currency=target_currency,
        financial_reconciliations=reconciliations,
    )



def build_issuer_profiles_from_store(
    store,
    issuer_ids,
    as_of: str,
    *,
    biotech_assessments=None,
    clinical_enrichment=None,
    clinical_enrichment_run_id: str | None = None,
    reporting_currency_by_issuer=None,
    source_coverage_by_issuer=None,
) -> tuple[IssuerProfile, ...]:
    """Build deterministic profiles for a discovered issuer batch.

    Issuers without biotech evidence receive UNKNOWN triage, never a negative
    classification. Per-issuer optional inputs are keyed by stable issuer ID.
    """
    from .biotech_candidates import assess_biotech_candidate

    if not isinstance(as_of, str) or not as_of.strip():
        raise ValueError("profile as-of date is required")
    try:
        parsed_as_of = date.fromisoformat(as_of)
    except ValueError as exc:
        raise ValueError("profile as-of date must be an ISO calendar date") from exc
    if parsed_as_of.isoformat() != as_of:
        raise ValueError("profile as-of date must use canonical YYYY-MM-DD format")
    if isinstance(issuer_ids, (str, bytes)):
        raise TypeError("issuer_ids must be a collection of issuer ID strings, not one string")
    try:
        supplied_ids = tuple(issuer_ids)
    except TypeError as exc:
        raise TypeError("issuer_ids must be an iterable of issuer ID strings") from exc
    if any(not isinstance(item, str) or not item.strip() for item in supplied_ids):
        raise ValueError("issuer_ids must contain non-empty strings")
    if len(set(supplied_ids)) != len(supplied_ids):
        raise ValueError("issuer_ids must be unique; duplicate issuer identities are not silently collapsed")
    ids = tuple(sorted(supplied_ids))
    from collections.abc import Mapping
    for name, value in (
        ("biotech_assessments", biotech_assessments),
        ("reporting_currency_by_issuer", reporting_currency_by_issuer),
        ("source_coverage_by_issuer", source_coverage_by_issuer),
    ):
        if value is not None and not isinstance(value, Mapping):
            raise TypeError(f"{name} must be a mapping keyed by issuer ID")
    assessments = biotech_assessments or {}
    currencies = reporting_currency_by_issuer or {}
    coverage_map = source_coverage_by_issuer or {}
    requested_ids = set(ids)
    for name, mapping in (
        ("biotech_assessments", assessments),
        ("reporting_currency_by_issuer", currencies),
        ("source_coverage_by_issuer", coverage_map),
    ):
        unexpected = set(mapping) - requested_ids
        if unexpected:
            raise ValueError(
                f"{name} contains issuer IDs outside this batch: {', '.join(sorted(map(str, unexpected)))}"
            )
    profiles = []
    for issuer_id in ids:
        assessment = assessments.get(issuer_id)
        if assessment is None:
            assessment = assess_biotech_candidate(issuer_id, ())
        elif not isinstance(assessment, BiotechCandidateAssessment):
            raise TypeError(f"biotech assessment for {issuer_id} must be a BiotechCandidateAssessment")
        elif assessment.issuer_id != issuer_id:
            raise ValueError(f"biotech assessment issuer mismatch for {issuer_id}")
        raw_coverage = coverage_map.get(issuer_id, ())
        if isinstance(raw_coverage, (str, bytes)):
            raise TypeError(f"source coverage for {issuer_id} must be a collection")
        coverage_items = tuple(raw_coverage)
        if any(not isinstance(item, SourceCoverage) for item in coverage_items):
            raise TypeError(f"source coverage for {issuer_id} must contain SourceCoverage objects")
        profiles.append(build_issuer_profile_from_store(
            store,
            issuer_id,
            as_of,
            assessment,
            clinical_enrichment=clinical_enrichment,
            clinical_enrichment_run_id=clinical_enrichment_run_id,
            reporting_currency=currencies.get(issuer_id),
            source_coverage=coverage_items,
        ))
    return tuple(profiles)



def build_and_store_issuer_profiles(
    universe,
    store,
    as_of: str,
    *,
    biotech_assessments=None,
    clinical_enrichment=None,
    clinical_enrichment_run_id: str | None = None,
    reporting_currency_by_issuer=None,
    source_coverage_by_issuer=None,
) -> tuple[IssuerProfile, ...]:
    """Build and persist one profile per issuer in a global universe snapshot."""
    from .issuers import Issuer
    issuers = getattr(universe, "issuers", None)
    if issuers is None or isinstance(issuers, (str, bytes)):
        raise TypeError("universe must expose an issuers collection")
    try:
        issuer_rows = tuple(issuers)
    except TypeError as exc:
        raise TypeError("universe issuers must be iterable") from exc
    if any(not isinstance(issuer, Issuer) for issuer in issuer_rows):
        raise TypeError("global universe issuers must be typed Issuer records")
    if any(not issuer.issuer_id.strip() for issuer in issuer_rows):
        raise ValueError("every universe issuer must have a non-empty stable issuer_id")
    issuer_ids = tuple(issuer.issuer_id for issuer in issuer_rows)
    if source_coverage_by_issuer is None:
        load_coverage = getattr(store, "load_source_coverage", None)
        if callable(load_coverage):
            markets_by_issuer = {
                issuer.issuer_id: {
                    issuer.domicile,
                    *(listing.country for listing in issuer.listings),
                }
                for issuer in issuer_rows
            }
            all_markets = tuple(sorted({
                market for markets in markets_by_issuer.values()
                for market in markets
            }))
            coverage_rows = load_coverage(all_markets, as_of)
            source_coverage_by_issuer = {
                issuer_id: tuple(
                    item for item in coverage_rows
                    if item.market.upper() in {
                        market.upper() for market in markets
                    }
                )
                for issuer_id, markets in markets_by_issuer.items()
            }
    profiles = build_issuer_profiles_from_store(
        store,
        issuer_ids,
        as_of,
        biotech_assessments=biotech_assessments,
        clinical_enrichment=clinical_enrichment,
        clinical_enrichment_run_id=clinical_enrichment_run_id,
        reporting_currency_by_issuer=reporting_currency_by_issuer,
        source_coverage_by_issuer=source_coverage_by_issuer,
    )
    save_profiles = getattr(store, "save_issuer_profiles", None)
    if callable(save_profiles):
        save_profiles(profiles)
    else:
        save_profile = getattr(store, "save_issuer_profile", None)
        if not callable(save_profile):
            raise TypeError("store must provide save_issuer_profiles or save_issuer_profile")
        for profile in profiles:
            save_profile(profile)
    return profiles
