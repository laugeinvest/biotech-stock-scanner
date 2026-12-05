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
    assert "ClinicalStudyLead" in result.coverage[0].warnings[0]


def test_clinical_enrichment_marks_malformed_client_warnings_as_failed():
    result = enrich_issuers_with_clinical_trials(
        (issuer(),), Client(((), "warning", ()))
    )
    assert result.coverage[0].state == "FAILED"
    assert "collection of strings" in result.coverage[0].warnings[0]


def test_clinical_enrichment_marks_malformed_conflict_ids_as_failed():
    result = enrich_issuers_with_clinical_trials(
        (issuer(),), Client(((), (), [None]))
    )
    assert result.coverage[0].state == "FAILED"
    assert "non-empty strings" in result.coverage[0].warnings[0]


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
