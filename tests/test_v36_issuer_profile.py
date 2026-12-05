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
