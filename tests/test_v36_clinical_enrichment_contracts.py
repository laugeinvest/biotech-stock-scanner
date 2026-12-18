from datetime import date

import pytest

from v36.clinical_enrichment import enrich_issuers_with_clinical_trials
from v36.issuers import Issuer


def issuer():
    return Issuer("issuer-1", "Example Bio", "US")


class Client:
    def __init__(self, response):
        self.response = response

    def search_issuer(self, issuer, **kwargs):
        return self.response


@pytest.mark.parametrize("issuers", [
    "issuer-1",
    [object()],
    None,
])
def test_clinical_enrichment_rejects_malformed_issuer_collections(issuers):
    with pytest.raises((TypeError, ValueError)):
        enrich_issuers_with_clinical_trials(issuers, Client(((), (), ())))


def test_clinical_enrichment_marks_malformed_client_studies_as_failed():
    result = enrich_issuers_with_clinical_trials(
        (issuer(),), Client(([object()], (), ()))
    )
    assert result.coverage[0].state == "FAILED"
    assert result.coverage[0].studies_found == 0
    assert "TypeError" in result.coverage[0].warnings[0]
    assert "ClinicalStudyLead" not in result.coverage[0].warnings[0]


def test_clinical_enrichment_marks_malformed_client_warnings_as_failed():
    result = enrich_issuers_with_clinical_trials(
        (issuer(),), Client(((), "warning", ()))
    )
    assert result.coverage[0].state == "FAILED"
    assert "TypeError" in result.coverage[0].warnings[0]
    assert "collection of strings" not in result.coverage[0].warnings[0]


def test_clinical_enrichment_marks_malformed_conflict_ids_as_failed():
    result = enrich_issuers_with_clinical_trials(
        (issuer(),), Client(((), (), [None]))
    )
    assert result.coverage[0].state == "FAILED"
    assert "TypeError" in result.coverage[0].warnings[0]
    assert "non-empty strings" not in result.coverage[0].warnings[0]


def test_clinical_enrichment_preserves_issuer_level_fault_isolation():
    class MixedClient:
        def search_issuer(self, issuer, **kwargs):
            if issuer.issuer_id == "issuer-a":
                raise RuntimeError("upstream unavailable")
            return (), (), ()

    issuers = (
        Issuer("issuer-a", "Alpha Bio", "US"),
        Issuer("issuer-b", "Beta Bio", "US"),
    )
    result = enrich_issuers_with_clinical_trials(issuers, MixedClient())
    states = {row.issuer_id: row.state for row in result.coverage}
    assert states == {"issuer-a": "FAILED", "issuer-b": "SUCCESS"}
    assert len(result.errors) == 1


def test_cross_issuer_study_conflict_marks_batch_coverage_partial():
    from datetime import datetime, timezone
    from v36.clinical_trials import ClinicalStudyLead

    retrieved = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def study(sponsor):
        return ClinicalStudyLead(
            nct_id="NCT12345678",
            title="Conflicting sponsor record",
            sponsor_name=sponsor,
            phase=(),
            overall_status="RECRUITING",
            start_date=None,
            primary_completion_date=None,
            conditions=(),
            interventions=(),
            source_url="https://clinicaltrials.gov/study/NCT12345678",
            retrieved_at=retrieved,
        )

    class ConflictingClient:
        def search_issuer(self, issuer, **kwargs):
            sponsor = "Alpha Bio" if issuer.issuer_id == "issuer-a" else "Beta Bio"
            return (study(sponsor),), (), ()

    issuers = (
        Issuer("issuer-a", "Alpha Bio", "US"),
        Issuer("issuer-b", "Beta Bio", "US"),
    )
    result = enrich_issuers_with_clinical_trials(issuers, ConflictingClient())

    assert result.studies == ()
    assert result.conflicted_study_ids == ("NCT12345678",)
    assert result.sponsor_matches == ()
    assert {row.issuer_id: row.state for row in result.coverage} == {
        "issuer-a": "PARTIAL",
        "issuer-b": "PARTIAL",
    }
    assert all(
        "conflicted across issuer queries" in row.warnings[-1]
        for row in result.coverage
    )


def test_cross_issuer_conflict_does_not_degrade_unaffected_issuer_coverage():
    from datetime import datetime, timezone
    from v36.clinical_trials import ClinicalStudyLead

    retrieved = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def study(nct_id, sponsor):
        return ClinicalStudyLead(
            nct_id=nct_id,
            title="Clinical study",
            sponsor_name=sponsor,
            phase=(),
            overall_status="RECRUITING",
            start_date=None,
            primary_completion_date=None,
            conditions=(),
            interventions=(),
            source_url=f"https://clinicaltrials.gov/study/{nct_id}",
            retrieved_at=retrieved,
        )

    class SelectiveConflictClient:
        def search_issuer(self, issuer, **kwargs):
            if issuer.issuer_id == "issuer-a":
                return (study("NCT12345678", "Alpha Bio"),), (), ()
            if issuer.issuer_id == "issuer-b":
                return (study("NCT12345678", "Beta Bio"),), (), ()
            return (study("NCT87654321", "Gamma Bio"),), (), ()

    issuers = (
        Issuer("issuer-a", "Alpha Bio", "US"),
        Issuer("issuer-b", "Beta Bio", "US"),
        Issuer("issuer-c", "Gamma Bio", "US"),
    )
    result = enrich_issuers_with_clinical_trials(issuers, SelectiveConflictClient())

    assert {row.issuer_id: row.state for row in result.coverage} == {
        "issuer-a": "PARTIAL",
        "issuer-b": "PARTIAL",
        "issuer-c": "SUCCESS",
    }
    assert {study.nct_id for study in result.studies} == {"NCT87654321"}


def test_clinical_enrichment_error_does_not_leak_arbitrary_exception_text():
    issuer = Issuer(
        issuer_id="fixture-issuer", legal_name="Example Therapeutics",
        domicile="US", listings=(),
    )

    class SensitiveClient:
        def search_issuer(self, *_args, **_kwargs):
            raise ValueError("private response payload must not appear in report")

    result = enrich_issuers_with_clinical_trials((issuer,), SensitiveClient())
    assert result.coverage[0].state == "FAILED"
    assert "ValueError" in result.errors[0]
    assert "private response payload" not in result.errors[0]
    assert "private response payload" not in result.coverage[0].warnings[0]
