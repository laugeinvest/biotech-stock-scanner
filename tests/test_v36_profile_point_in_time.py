from datetime import date, datetime, timezone
from decimal import Decimal

from v36.biotech_candidates import BiotechCandidateAssessment
from v36.clinical_enrichment import (
    ClinicalIssuerCoverage,
    ClinicalTrialsEnrichment,
)
from v36.clinical_trials import ClinicalStudyLead, SponsorMatch
from v36.coverage import SourceCoverage
from v36.fx import FxRate
from v36.models import FinancialFact
from v36.issuer_profile import build_issuer_profile_from_store
from v36.store import V36Store


def assessment():
    return BiotechCandidateAssessment(
        "issuer-1", "REVIEW", ("PIPELINE_DISCLOSURE",), 0, 1,
        ("https://issuer.example/pipeline",), "Review only",
    )


def financial_fact(retrieved_at):
    return FinancialFact(
        Decimal("100"), "EUR", date(2025, 12, 31),
        "https://issuer.example/report", "Issuer",
        retrieved_at, "cash", True,
    )


def clinical_study(retrieved_at):
    return ClinicalStudyLead(
        "NCT00000001", "Example phase 2 study", "Example Bio",
        ("PHASE2",), "RECRUITING", None, None, ("Condition",), ("Drug",),
        "https://clinicaltrials.gov/study/NCT00000001", retrieved_at,
    )


def test_profile_excludes_financial_facts_retrieved_after_as_of(tmp_path):
    store = V36Store(tmp_path / "point-in-time-facts.sqlite")
    try:
        store.save_financial_fact(
            "issuer-1", "cash", financial_fact(date(2026, 2, 2))
        )
        profile = build_issuer_profile_from_store(
            store, "issuer-1", "2026-02-01", assessment()
        )
        assert profile.financial_reconciliations == ()
        assert profile.financial_conversions == ()
    finally:
        store.close()


def test_profile_excludes_fx_rates_retrieved_after_as_of(tmp_path):
    store = V36Store(tmp_path / "point-in-time-fx.sqlite")
    try:
        store.save_financial_fact(
            "issuer-1", "cash", financial_fact(date(2026, 1, 15))
        )
        store.save_fx_rate(FxRate(
            "EUR", "USD", Decimal("1.1"), date(2025, 12, 31),
            "ECB", "https://ecb.example/rates",
            date(2026, 2, 2), True,
        ))
        profile = build_issuer_profile_from_store(
            store, "issuer-1", "2026-02-01", assessment(),
            reporting_currency="USD",
        )
        assert len(profile.financial_conversions) == 1
        assert profile.financial_conversions[0].fx_rate is None
    finally:
        store.close()


def test_profile_excludes_clinical_trials_retrieved_after_as_of(tmp_path):
    store = V36Store(tmp_path / "point-in-time-clinical.sqlite")
    try:
        enrichment = ClinicalTrialsEnrichment(
            studies=(clinical_study(datetime(2026, 2, 2, tzinfo=timezone.utc)),),
            sponsor_matches=(SponsorMatch(
                "issuer-1", "NCT00000001", "EXACT_NAME_REVIEW", 0.99,
                "Sponsor name requires review",
            ),),
            coverage=(ClinicalIssuerCoverage("issuer-1", "SUCCESS", 1, 1),),
            conflicted_study_ids=(),
            errors=(),
        )
        profile = build_issuer_profile_from_store(
            store, "issuer-1", "2026-02-01", assessment(),
            clinical_enrichment=enrichment,
        )
        assert profile.clinical_trial_links == ()
    finally:
        store.close()


def test_profile_excludes_source_coverage_retrieved_after_as_of(tmp_path):
    store = V36Store(tmp_path / "point-in-time-coverage.sqlite")
    try:
        future_coverage = SourceCoverage(
            "EDINET", "JP", "SUCCESS",
            datetime(2026, 2, 2, tzinfo=timezone.utc), 10, 10, 0,
        )
        profile = build_issuer_profile_from_store(
            store, "issuer-1", "2026-02-01", assessment(),
            source_coverage=(future_coverage,),
        )
        assert profile.source_coverage == ()
    finally:
        store.close()



def test_global_profile_builder_attaches_relevant_market_coverage_automatically(tmp_path):
    from types import SimpleNamespace
    from v36.issuers import Issuer, Listing
    from v36.coverage import SourceCoverage
    from v36.issuer_profile import build_and_store_issuer_profiles

    store = V36Store(tmp_path / "auto-market-coverage.sqlite")
    try:
        store.save_coverages((
            SourceCoverage(
                "SEC EDGAR", "US", "SUCCESS",
                datetime(2026, 2, 1, 12, tzinfo=timezone.utc),
                100, 100, 0,
            ),
            SourceCoverage(
                "EDINET", "JP", "SUCCESS",
                datetime(2026, 2, 1, 12, tzinfo=timezone.utc),
                50, 50, 0,
            ),
        ))
        issuer = Issuer(
            "issuer-1", "Example Bio", "ZZ",
            listings=(Listing("EXB", "NASDAQ", "US", "USD", is_primary=True),),
        )
        profiles = build_and_store_issuer_profiles(
            SimpleNamespace(issuers=(issuer,)), store, "2026-02-02"
        )
        assert len(profiles) == 1
        assert [(row.source_name, row.market) for row in profiles[0].source_coverage] == [
            ("SEC EDGAR", "US")
        ]
    finally:
        store.close()
