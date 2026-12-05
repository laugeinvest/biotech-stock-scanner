import pytest
from datetime import datetime,timezone
from v36.issuer_profile import build_issuer_profile
from v36.biotech_candidates import BiotechCandidateAssessment
from v36.clinical_trials import ClinicalStudyLead,SponsorMatch
from v36.coverage import SourceCoverage

def assessment(issuer="issuer-1"):
    return BiotechCandidateAssessment(issuer,"REVIEW",("PIPELINE_DISCLOSURE",),0,1,
        ("https://issuer.example/pipeline",),"Review only")

def study(nct="NCT01234567"):
    return ClinicalStudyLead(nct,"Phase 2 trial","Example Bio",("PHASE2",),"RECRUITING",
        "2026-01-01","2027-01-01",("Cancer",),("Drug",),
        f"https://clinicaltrials.gov/study/{nct}",datetime(2026,12,5,tzinfo=timezone.utc))

def match(nct="NCT01234567",issuer="issuer-1",status="EXACT_NAME_REVIEW"):
    return SponsorMatch(issuer,nct,status,.99,"Name match is review only")

def test_builds_unified_profile_with_reviewable_clinical_trial_link():
    profile=build_issuer_profile("issuer-1","2026-12-05",assessment(),
        (study(),),(match(),))
    assert len(profile.clinical_trial_links)==1
    assert profile.clinical_trial_links[0].sponsor_match.status=="EXACT_NAME_REVIEW"

def test_other_issuer_sponsor_match_is_not_attached():
    profile=build_issuer_profile("issuer-1","2026-12-05",assessment(),
        (study(),),(match(issuer="issuer-2"),))
    assert profile.clinical_trial_links==()

def test_conflicting_study_records_are_quarantined():
    profile=build_issuer_profile("issuer-1","2026-12-05",assessment(),
        (study(),study().__class__(**{**study().__dict__,"title":"Different title"}),study()),(match(),))
    assert profile.clinical_trial_links==()
    assert any("Conflicting ClinicalTrials.gov" in warning for warning in profile.warnings)

def test_failed_source_is_visible_in_profile_warnings():
    source=SourceCoverage("EDINET","JP","FAILED",None,0,0,0,warnings=("API unavailable",))
    profile=build_issuer_profile("issuer-1","2026-12-05",assessment(),source_coverage=(source,))
    assert any("FAILED" in warning for warning in profile.warnings)
    assert "API unavailable" in profile.warnings

def test_biotech_assessment_must_belong_to_profile_issuer():
    with pytest.raises(ValueError):
        build_issuer_profile("issuer-1","2026-12-05",assessment("issuer-2"))


def test_no_match_and_unknown_sponsor_records_are_not_attached_to_profile():
    profile=build_issuer_profile("issuer-1","2026-12-05",assessment(),
        (study(),),(match(status="NO_MATCH"),match(status="UNKNOWN")))
    assert profile.clinical_trial_links==()

def test_profile_marks_trial_sponsor_link_as_manual_review():
    profile=build_issuer_profile("issuer-1","2026-12-05",assessment(),
        (study(),),(match(),))
    assert any("manual entity verification required" in warning for warning in profile.warnings)


def test_identical_trial_content_with_different_fetch_times_is_not_quarantined():
    first=study()
    later=first.__class__(**{**first.__dict__,"retrieved_at":datetime(2026,12,6,tzinfo=timezone.utc)})
    profile=build_issuer_profile("issuer-1","2026-12-06",assessment(),
        (first,later),(match(),))
    assert len(profile.clinical_trial_links)==1
    assert not any("Conflicting ClinicalTrials.gov" in warning for warning in profile.warnings)


def test_profile_exposes_cross_market_financial_conversion_and_preserves_source_fact():
    from datetime import date
    from decimal import Decimal
    from v36.models import FinancialFact
    from v36.fx import FxRate
    source=FinancialFact(Decimal("100"),"EUR",date(2025,12,31),
        "https://issuer.example/annual-report","ESEF",date(2026,1,3),"cash",False)
    rate=FxRate("EUR","USD",Decimal("1.10"),date(2025,12,31),
        "Official FX","https://fx.example/rates",date(2026,1,2),True)
    profile=build_issuer_profile("issuer-1","2026-12-05",assessment(),
        financial_facts=(source,),fx_rates=(rate,),reporting_currency="USD")
    assert profile.reporting_currency=="USD"
    assert profile.financial_conversions[0].converted_value==Decimal("110.00")
    assert profile.financial_conversions[0].original_fact==source
    assert profile.financial_conversions[0].status=="CONVERTED_UNVERIFIED"
    assert any("remain unverified" in warning for warning in profile.warnings)


def test_profile_requires_reporting_currency_when_financial_facts_are_supplied():
    from datetime import date
    from decimal import Decimal
    from v36.models import FinancialFact
    source=FinancialFact(Decimal("100"),"EUR",date(2025,12,31),
        "https://issuer.example/annual-report","ESEF",date(2026,1,3),"cash",False)
    with pytest.raises(ValueError,match="reporting_currency"):
        build_issuer_profile("issuer-1","2026-12-05",assessment(),financial_facts=(source,))


def test_profile_rejects_non_iso_or_non_calendar_as_of_dates():
    for invalid in ("2026-2-5", "2026-02-30", "2026-12-05T00:00:00Z", ""):
        with pytest.raises(ValueError, match="as-of date"):
            build_issuer_profile("issuer-1", invalid, assessment())


def test_profile_rejects_non_string_as_of_date_cleanly():
    with pytest.raises(ValueError, match="as-of date"):
        build_issuer_profile("issuer-1", None, assessment())

def test_single_source_financial_reconciliation_is_explicitly_unconfirmed():
    from datetime import date
    from decimal import Decimal
    from v36.financial_reconciliation import FinancialFactResolution
    resolution = FinancialFactResolution(
        "issuer-1", "cash", "SINGLE_SOURCE", date(2025, 12, 31), "USD",
        "cash", Decimal("100"), 1, 1, ("https://issuer.example/report",),
        False, "Only one source is available",
    )
    profile = build_issuer_profile(
        "issuer-1", "2026-12-05", assessment(), financial_reconciliations=(resolution,)
    )
    assert any("independent corroboration is absent" in item for item in profile.warnings)
    assert any("unverified source observations" in item for item in profile.warnings)


def test_corroborated_financial_reconciliation_is_not_called_accounting_verified():
    from datetime import date
    from decimal import Decimal
    from v36.financial_reconciliation import FinancialFactResolution
    resolution = FinancialFactResolution(
        "issuer-1", "cash", "CORROBORATED", date(2025, 12, 31), "USD",
        "cash", Decimal("100"), 2, 2,
        ("https://issuer.example/report", "https://regulator.example/filing"),
        True, "Matching values are corroboration",
    )
    profile = build_issuer_profile(
        "issuer-1", "2026-12-05", assessment(), financial_reconciliations=(resolution,)
    )
    assert any("not accounting-verified" in item for item in profile.warnings)



def test_profile_can_be_assembled_from_persisted_financial_observations(tmp_path):
    from datetime import date
    from decimal import Decimal
    from v36.models import FinancialFact
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "profiles.sqlite")
    fact = FinancialFact(
        Decimal("1250000"), "EUR", date(2025, 12, 31),
        "https://issuer.example/report", "ESEF", date(2026, 2, 1),
        "cash", False,
    )
    store.save_financial_fact("issuer-1", "cash", fact)
    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment()
    )
    assert profile.financial_reconciliations[0].concept == "cash"
    assert profile.financial_reconciliations[0].status == "SINGLE_SOURCE"
    assert profile.financial_reconciliations[0].value == Decimal("1250000")
    assert profile.financial_reconciliations[0].source_urls == (
        "https://issuer.example/report",
    )
    assert any("independent corroboration is absent" in item for item in profile.warnings)
    store.close()


def test_profile_from_store_links_only_trials_attributed_to_requested_issuer(tmp_path):
    from v36.clinical_enrichment import (
        ClinicalIssuerCoverage, ClinicalTrialsEnrichment,
    )
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "clinical.sqlite")
    enrichment = ClinicalTrialsEnrichment(
        (study(),),
        (match(issuer="issuer-1"), match("NCT99999999", issuer="issuer-2")),
        (ClinicalIssuerCoverage("issuer-1", "SUCCESS", 1, 1),),
        (),
        (),
    )
    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment(),
        clinical_enrichment=enrichment,
    )
    assert len(profile.clinical_trial_links) == 1
    assert profile.clinical_trial_links[0].study.nct_id == "NCT01234567"
    store.close()



def test_profile_batch_builder_creates_unknown_profiles_without_biotech_evidence(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "batch.sqlite")
    profiles = build_issuer_profiles_from_store(
        store, ["issuer-2", "issuer-1", "issuer-2"], "2026-12-05"
    )
    assert [profile.issuer_id for profile in profiles] == ["issuer-1", "issuer-2"]
    assert all(profile.biotech_assessment.triage_status == "UNKNOWN" for profile in profiles)
    assert all(any("No biotech-specific evidence" in item for item in profile.warnings)
               for profile in profiles)
    store.close()


def test_profile_batch_builder_rejects_assessment_for_wrong_issuer(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "batch-mismatch.sqlite")
    with pytest.raises(ValueError, match="issuer mismatch"):
        build_issuer_profiles_from_store(
            store, ["issuer-1"], "2026-12-05",
            biotech_assessments={"issuer-1": assessment("issuer-2")},
        )
    store.close()



def test_global_universe_profile_builder_persists_every_profile(tmp_path):
    from types import SimpleNamespace
    from v36.issuers import Issuer
    from v36.store import V36Store
    from v36.issuer_profile import build_and_store_issuer_profiles

    store = V36Store(tmp_path / "global-profiles.sqlite")
    universe = SimpleNamespace(issuers=(
        Issuer("issuer-2", "Second Bio", "US"),
        Issuer("issuer-1", "First Bio", "DK"),
    ))
    profiles = build_and_store_issuer_profiles(
        universe, store, "2026-12-05"
    )
    stored = store.issuer_profile_rows()
    assert [item.issuer_id for item in profiles] == ["issuer-1", "issuer-2"]
    assert {item["issuer_id"] for item in stored} == {"issuer-1", "issuer-2"}
    assert all(item["payload"]["biotech_assessment"]["triage_status"] == "UNKNOWN"
               for item in stored)
    store.close()


def test_global_universe_profile_builder_rejects_missing_issuer_collection():
    from types import SimpleNamespace
    from v36.issuer_profile import build_and_store_issuer_profiles

    with pytest.raises(TypeError, match="issuers"):
        build_and_store_issuer_profiles(SimpleNamespace(), object(), "2026-12-05")



def test_profile_from_store_converts_using_persisted_dated_fx_rate(tmp_path):
    from datetime import date
    from decimal import Decimal
    from v36.models import FinancialFact
    from v36.fx import FxRate
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "fx-profile.sqlite")
    fact = FinancialFact(
        Decimal("100"), "EUR", date(2025, 12, 31),
        "https://issuer.example/report", "ESEF", date(2026, 2, 1),
        "cash", False,
    )
    rate = FxRate(
        "EUR", "USD", Decimal("1.10"), date(2025, 12, 31),
        "Official FX", "https://fx.example/rates", date(2026, 1, 2), True,
    )
    store.save_financial_fact("issuer-1", "cash", fact)
    store.save_fx_rate(rate)
    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment(),
        reporting_currency="USD",
    )
    assert profile.financial_conversions[0].converted_value == Decimal("110.00")
    assert profile.financial_conversions[0].original_fact == fact
    assert profile.reporting_currency == "USD"
    store.close()


def test_profile_from_store_does_not_guess_reporting_currency_for_mixed_currencies(tmp_path):
    from datetime import date
    from decimal import Decimal
    from v36.models import FinancialFact
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "mixed-currency.sqlite")
    for currency in ("EUR", "USD"):
        store.save_financial_fact(
            "issuer-1", "cash",
            FinancialFact(
                Decimal("100"), currency, date(2025, 12, 31),
                f"https://issuer.example/{currency}", "source",
                date(2026, 2, 1), "cash", False,
            ),
        )
    with pytest.raises(ValueError, match="reporting_currency"):
        build_issuer_profile_from_store(
            store, "issuer-1", "2026-12-05", assessment()
        )
    store.close()



def test_store_saves_profile_batches_idempotently(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "batch-save.sqlite")
    profiles = build_issuer_profiles_from_store(
        store, ["issuer-1", "issuer-2"], "2026-12-05"
    )
    first_ids = store.save_issuer_profiles(profiles)
    second_ids = store.save_issuer_profiles(profiles)
    assert first_ids == second_ids
    assert len(store.issuer_profile_rows()) == 2
    store.close()


def test_store_validates_entire_profile_batch_before_writing(tmp_path):
    from dataclasses import fields
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "batch-atomic.sqlite")
    profiles = build_issuer_profiles_from_store(
        store, ["issuer-1", "issuer-2"], "2026-12-05"
    )
    # Simulate a corrupted object that bypassed the frozen dataclass constructor.
    invalid = object.__new__(type(profiles[1]))
    for field in fields(profiles[1]):
        object.__setattr__(invalid, field.name, getattr(profiles[1], field.name))
    object.__setattr__(invalid, "as_of", "2026-2-5")
    with pytest.raises(ValueError, match="canonical"):
        store.save_issuer_profiles((profiles[0], invalid))
    assert store.issuer_profile_rows() == []
    store.close()



def test_clinical_enrichment_round_trips_from_sqlite_as_typed_evidence(tmp_path):
    from v36.clinical_enrichment import (
        ClinicalIssuerCoverage, ClinicalTrialsEnrichment,
    )
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "clinical-roundtrip.sqlite")
    enrichment = ClinicalTrialsEnrichment(
        studies=(study(),),
        sponsor_matches=(match(),),
        coverage=(ClinicalIssuerCoverage("issuer-1", "SUCCESS", 1, 1),),
        conflicted_study_ids=(),
        errors=(),
    )
    run_id = store.save_clinical_enrichment(enrichment, "2026-12-05")
    restored = store.load_clinical_enrichment(run_id)
    assert restored == enrichment
    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment(),
        clinical_enrichment=restored,
    )
    assert profile.clinical_trial_links[0].study.nct_id == "NCT01234567"
    store.close()


def test_loading_unknown_clinical_enrichment_run_fails_explicitly(tmp_path):
    from v36.store import V36Store

    store = V36Store(tmp_path / "missing-clinical.sqlite")
    with pytest.raises(KeyError, match="not found"):
        store.load_clinical_enrichment("missing-run")
    store.close()



def test_profile_builder_loads_clinical_snapshot_directly_by_run_id(tmp_path):
    from v36.clinical_enrichment import ClinicalIssuerCoverage, ClinicalTrialsEnrichment
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "clinical-run-id.sqlite")
    enrichment = ClinicalTrialsEnrichment(
        (study(),), (match(),),
        (ClinicalIssuerCoverage("issuer-1", "SUCCESS", 1, 1),), (), (),
    )
    run_id = store.save_clinical_enrichment(enrichment, "2026-12-05")
    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment(),
        clinical_enrichment_run_id=run_id,
    )
    assert profile.clinical_trial_links[0].study.nct_id == "NCT01234567"
    store.close()


def test_profile_builder_rejects_two_clinical_snapshot_inputs(tmp_path):
    from v36.clinical_enrichment import ClinicalTrialsEnrichment
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "clinical-two-inputs.sqlite")
    with pytest.raises(ValueError, match="not both"):
        build_issuer_profile_from_store(
            store, "issuer-1", "2026-12-05", assessment(),
            clinical_enrichment=ClinicalTrialsEnrichment((), (), (), (), ()),
            clinical_enrichment_run_id="run-id",
        )
    store.close()



def test_profile_reconciles_each_financial_reporting_period_independently(tmp_path):
    from datetime import date
    from decimal import Decimal
    from v36.models import FinancialFact
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "periods.sqlite")
    for year, amount in ((2024, "80"), (2025, "100")):
        store.save_financial_fact(
            "issuer-1", "cash",
            FinancialFact(
                Decimal(amount), "EUR", date(year, 12, 31),
                f"https://issuer.example/{year}", "ESEF",
                date(year + 1, 2, 1), "cash", True,
            ),
        )
    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment()
    )
    assert len(profile.financial_reconciliations) == 2
    assert {item.period_end for item in profile.financial_reconciliations} == {
        date(2024, 12, 31), date(2025, 12, 31)
    }
    assert all(item.status == "SINGLE_SOURCE" for item in profile.financial_reconciliations)
    store.close()



def test_profile_with_no_financial_facts_ignores_stored_fx_rates(tmp_path):
    from datetime import date
    from decimal import Decimal
    from v36.fx import FxRate
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "orphan-fx.sqlite")
    store.save_fx_rate(FxRate(
        "EUR", "USD", Decimal("1.10"), date(2025, 12, 31),
        "Official FX", "https://fx.example/rates", date(2026, 1, 2), True,
    ))
    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment()
    )
    assert profile.financial_conversions == ()
    assert profile.reporting_currency is None
    store.close()



def test_profile_builder_does_not_replace_explicit_empty_reporting_currency(tmp_path):
    from datetime import date
    from decimal import Decimal
    from v36.models import FinancialFact
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "empty-currency.sqlite")
    store.save_financial_fact(
        "issuer-1", "cash",
        FinancialFact(
            Decimal("100"), "EUR", date(2025, 12, 31),
            "https://issuer.example/report", "ESEF",
            date(2026, 2, 1), "cash", True,
        ),
    )
    with pytest.raises(ValueError, match="reporting currency"):
        build_issuer_profile_from_store(
            store, "issuer-1", "2026-12-05", assessment(),
            reporting_currency="",
        )
    store.close()



@pytest.mark.parametrize("issuer_ids", ["issuer-1", b"issuer-1", None, 42])
def test_profile_batch_builder_rejects_non_collection_issuer_ids(tmp_path, issuer_ids):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "bad-issuer-ids.sqlite")
    with pytest.raises(TypeError, match="issuer_ids"):
        build_issuer_profiles_from_store(store, issuer_ids, "2026-12-05")
    store.close()



@pytest.mark.parametrize("kwargs", [
    {"biotech_assessments": []},
    {"reporting_currency_by_issuer": []},
    {"source_coverage_by_issuer": "issuer-1"},
])
def test_profile_batch_builder_requires_mapping_inputs(tmp_path, kwargs):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "bad-mappings.sqlite")
    with pytest.raises(TypeError, match="must be a mapping"):
        build_issuer_profiles_from_store(
            store, ["issuer-1"], "2026-12-05", **kwargs
        )
    store.close()



def test_profile_batch_builder_rejects_untyped_biotech_assessment(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "bad-assessment.sqlite")
    with pytest.raises(TypeError, match="BiotechCandidateAssessment"):
        build_issuer_profiles_from_store(
            store, ["issuer-1"], "2026-12-05",
            biotech_assessments={"issuer-1": object()},
        )
    store.close()


def test_profile_batch_builder_rejects_untyped_source_coverage(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "bad-coverage.sqlite")
    with pytest.raises(TypeError, match="SourceCoverage"):
        build_issuer_profiles_from_store(
            store, ["issuer-1"], "2026-12-05",
            source_coverage_by_issuer={"issuer-1": [object()]},
        )
    store.close()



@pytest.mark.parametrize("as_of", ["", "2026-2-5", "2026-02-30", None])
def test_empty_profile_batch_still_validates_as_of_date(tmp_path, as_of):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "empty-batch-date.sqlite")
    with pytest.raises(ValueError, match="as-of date"):
        build_issuer_profiles_from_store(store, [], as_of)
    store.close()



@pytest.mark.parametrize("issuers", ["issuer-1", [object()], [type("BadIssuer", (), {"issuer_id": ""})()]])
def test_global_universe_profile_builder_rejects_malformed_issuer_collections(tmp_path, issuers):
    from types import SimpleNamespace
    from v36.store import V36Store
    from v36.issuer_profile import build_and_store_issuer_profiles

    store = V36Store(tmp_path / "bad-universe-issuers.sqlite")
    with pytest.raises((TypeError, ValueError)):
        build_and_store_issuer_profiles(
            SimpleNamespace(issuers=issuers), store, "2026-12-05"
        )
    store.close()



def test_issuer_profile_batch_persistence_survives_database_reopen(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    database = tmp_path / "profile-reopen.sqlite"
    store = V36Store(database)
    profiles = build_issuer_profiles_from_store(
        store, ["issuer-1"], "2026-12-05"
    )
    saved_ids = store.save_issuer_profiles(profiles)
    store.close()

    reopened = V36Store(database)
    rows = reopened.issuer_profile_rows("issuer-1")
    assert len(rows) == 1
    assert rows[0]["profile_id"] == saved_ids[0]
    assert rows[0]["payload"]["issuer_id"] == "issuer-1"
    reopened.close()



def test_profile_batch_builder_rejects_duplicate_issuer_ids(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "duplicate-ids.sqlite")
    with pytest.raises(ValueError, match="must be unique"):
        build_issuer_profiles_from_store(
            store, ["issuer-1", "issuer-1"], "2026-12-05"
        )
    store.close()



@pytest.mark.parametrize("kwargs", [
    {"biotech_assessments": {"not-in-batch": assessment()}},
    {"reporting_currency_by_issuer": {"not-in-batch": "USD"}},
    {"source_coverage_by_issuer": {"not-in-batch": ()}},
])
def test_profile_batch_builder_rejects_unrequested_issuer_mapping_keys(tmp_path, kwargs):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profiles_from_store

    store = V36Store(tmp_path / "unexpected-issuer-key.sqlite")
    with pytest.raises(ValueError, match="outside this batch"):
        build_issuer_profiles_from_store(
            store, ["issuer-1"], "2026-12-05", **kwargs
        )
    store.close()



@pytest.mark.parametrize("run_id", ["", "  ", 123])
def test_profile_builder_rejects_invalid_clinical_enrichment_run_id(tmp_path, run_id):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "invalid-clinical-run-id.sqlite")
    with pytest.raises(ValueError, match="run_id"):
        build_issuer_profile_from_store(
            store, "issuer-1", "2026-12-05", assessment(),
            clinical_enrichment_run_id=run_id,
        )
    store.close()



def test_profile_builder_rejects_untyped_biotech_assessment():
    from v36.issuer_profile import build_issuer_profile
    with pytest.raises(TypeError, match="BiotechCandidateAssessment"):
        build_issuer_profile("issuer-1", "2026-12-05", object())


@pytest.mark.parametrize("kwargs,expected", [
    ({"clinical_studies": [object()]}, "ClinicalStudyLead"),
    ({"sponsor_matches": [object()]}, "SponsorMatch"),
    ({"source_coverage": [object()]}, "SourceCoverage"),
    ({"financial_facts": [object()]}, "FinancialFact"),
    ({"fx_rates": [object()]}, "FxRate"),
    ({"financial_reconciliations": [object()]}, "FinancialFactResolution"),
])
def test_profile_builder_rejects_untyped_evidence_collections(kwargs, expected):
    from v36.issuer_profile import build_issuer_profile
    with pytest.raises(TypeError, match=expected):
        build_issuer_profile(
            "issuer-1", "2026-12-05", assessment(), **kwargs
        )



@pytest.mark.parametrize("kwargs,expected", [
    ({"runway": object()}, "SecRunwayEstimate"),
    ({"debt_position": object()}, "DebtPosition"),
    ({"share_count_position": object()}, "ShareCountPosition"),
    ({"dilution_summary": object()}, "DilutionSummary"),
])
def test_profile_builder_rejects_untyped_financial_summaries(kwargs, expected):
    from v36.issuer_profile import build_issuer_profile
    with pytest.raises(TypeError, match=expected):
        build_issuer_profile(
            "issuer-1", "2026-12-05", assessment(), **kwargs
        )



def test_global_universe_profile_builder_requires_typed_issuer_objects(tmp_path):
    from types import SimpleNamespace
    from v36.store import V36Store
    from v36.issuer_profile import build_and_store_issuer_profiles

    store = V36Store(tmp_path / "fake-issuer-object.sqlite")
    with pytest.raises(TypeError, match="typed Issuer"):
        build_and_store_issuer_profiles(
            SimpleNamespace(issuers=[SimpleNamespace(issuer_id="issuer-1")]),
            store, "2026-12-05",
        )
    store.close()



def test_profile_builder_loads_only_relevant_dated_fx_pairs(tmp_path):
    from datetime import date
    from decimal import Decimal
    from v36.fx import FxRate
    from v36.models import FinancialFact
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile_from_store

    store = V36Store(tmp_path / "scoped-fx.sqlite")
    period = date(2025, 12, 31)
    store.save_financial_fact(
        "issuer-1", "cash",
        FinancialFact(Decimal("100"), "EUR", period,
                      "https://issuer.example/report", "Issuer",
                      date(2026, 2, 1), "cash", True),
    )
    store.save_fx_rate(FxRate(
        "EUR", "USD", Decimal("1.1"), period, "ECB",
        "https://ecb.example/rates", date(2026, 1, 2), True,
    ))
    store.save_fx_rate(FxRate(
        "JPY", "USD", Decimal("0.01"), period, "BOJ",
        "https://boj.example/rates", date(2026, 1, 2), True,
    ))
    calls = []
    original = store.load_fx_rates
    def tracked(base_currency=None, quote_currency=None, effective_date=None):
        calls.append((base_currency, quote_currency, effective_date))
        return original(base_currency, quote_currency, effective_date)
    store.load_fx_rates = tracked

    profile = build_issuer_profile_from_store(
        store, "issuer-1", "2026-12-05", assessment(),
        reporting_currency="USD",
    )
    assert calls == [("EUR", "USD", "2025-12-31")]
    assert profile.financial_conversions[0].converted_value == Decimal("110.0")
    store.close()



def test_direct_profile_builder_excludes_evidence_retrieved_after_as_of():
    from datetime import date, datetime, timezone
    from decimal import Decimal
    from v36.models import FinancialFact
    from v36.fx import FxRate

    future_study = study().__class__(**{
        **study().__dict__,
        "retrieved_at": datetime(2026, 12, 6, tzinfo=timezone.utc),
    })
    future_fact = FinancialFact(
        Decimal("100"), "USD", date(2026, 12, 5),
        "https://issuer.example/report", "Issuer",
        date(2026, 12, 6), "cash", True,
    )
    future_rate = FxRate(
        "EUR", "USD", Decimal("1.1"), date(2026, 12, 5),
        "ECB", "https://ecb.example/rates", date(2026, 12, 6), True,
    )
    profile = build_issuer_profile(
        "issuer-1", "2026-12-05", assessment(),
        clinical_studies=(future_study,),
        sponsor_matches=(match(),),
        financial_facts=(future_fact,),
        fx_rates=(future_rate,),
        reporting_currency="USD",
    )
    assert profile.clinical_trial_links == ()
    assert profile.financial_conversions == ()



def test_profile_store_rejects_non_collection_and_untyped_rows(tmp_path):
    from v36.store import V36Store
    store = V36Store(tmp_path / "profile-store-types.sqlite")
    try:
        with pytest.raises(TypeError, match="tuple or list"):
            store.save_issuer_profiles(iter(()))
        with pytest.raises(TypeError, match="IssuerProfile"):
            store.save_issuer_profiles((object(),))
        assert store.issuer_profile_rows() == []
    finally:
        store.close()


def test_profile_store_rejects_duplicate_issuer_profiles_before_write(tmp_path):
    from v36.store import V36Store
    from v36.issuer_profile import build_issuer_profile
    store = V36Store(tmp_path / "profile-store-duplicates.sqlite")
    profile = build_issuer_profile("issuer-1", "2026-12-05", assessment())
    try:
        with pytest.raises(ValueError, match="duplicate issuer IDs"):
            store.save_issuer_profiles((profile, profile))
        assert store.issuer_profile_rows() == []
    finally:
        store.close()
