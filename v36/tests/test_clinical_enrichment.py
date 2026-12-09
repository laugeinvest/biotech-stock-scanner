from datetime import datetime, timezone
import unittest

from v36.clinical_enrichment import enrich_issuers_with_clinical_trials
from v36.clinical_trials import normalize_clinical_study
from v36.issuers import Issuer


NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def study(nct, sponsor, title=None):
    return normalize_clinical_study({
        "protocolSection": {
            "identificationModule": {
                "nctId": nct,
                "briefTitle": title or f"Study {nct}",
                "organization": {"fullName": sponsor},
            },
            "designModule": {"phases": ["PHASE2"]},
            "statusModule": {"overallStatus": "RECRUITING"},
        }
    }, NOW)


class FakeClinicalClient:
    def __init__(self, results=None, failures=()):
        self.results = results or {}
        self.failures = set(failures)
        self.calls = []

    def search_issuer(self, issuer, **kwargs):
        self.calls.append((issuer.issuer_id, kwargs))
        if issuer.issuer_id in self.failures:
            raise TimeoutError("temporary API failure")
        return self.results.get(issuer.issuer_id, ((), (), ()))


class ClinicalEnrichmentTests(unittest.TestCase):
    def test_enrichment_returns_review_leads_without_confirming_sponsorship(self):
        issuer = Issuer("issuer-a", "Example Bio", "US")
        client = FakeClinicalClient({
            "issuer-a": ((study("NCT00000001", "Example Bio"),), (), ()),
        })
        result = enrich_issuers_with_clinical_trials((issuer,), client)
        assert len(result.studies) == 1
        assert len(result.sponsor_matches) == 1
        assert result.sponsor_matches[0].status == "EXACT_NAME_REVIEW"
        assert "require verification" in result.sponsor_matches[0].warning
        assert result.coverage[0].state == "SUCCESS"


    def test_no_match_sponsor_records_are_not_promoted_to_issuer_links(self):
        issuer = Issuer("issuer-a", "Example Bio", "US")
        client = FakeClinicalClient({
            "issuer-a": ((study("NCT00000002", "Unrelated Hospital"),), (), ()),
        })
        result = enrich_issuers_with_clinical_trials((issuer,), client)
        assert len(result.studies) == 1
        assert result.sponsor_matches == ()


    def test_one_issuer_api_failure_does_not_abort_other_issuers(self):
        issuers = (
            Issuer("issuer-a", "Alpha Bio", "US"),
            Issuer("issuer-b", "Beta Bio", "GB"),
        )
        client = FakeClinicalClient(
            {"issuer-b": ((study("NCT00000003", "Beta Bio"),), (), ())},
            failures=("issuer-a",),
        )
        result = enrich_issuers_with_clinical_trials(issuers, client)
        states = {item.issuer_id: item.state for item in result.coverage}
        assert states == {"issuer-a": "FAILED", "issuer-b": "SUCCESS"}
        assert len(result.sponsor_matches) == 1
        assert len(result.errors) == 1


    def test_max_issuer_limit_is_deterministic_and_unprocessed_issuers_are_visible(self):
        issuers = (
            Issuer("issuer-c", "Gamma Bio", "US"),
            Issuer("issuer-a", "Alpha Bio", "US"),
            Issuer("issuer-b", "Beta Bio", "US"),
        )
        client = FakeClinicalClient()
        result = enrich_issuers_with_clinical_trials(issuers, client, max_issuers=2)
        assert [call[0] for call in client.calls] == ["issuer-a", "issuer-b"]
        states = {item.issuer_id: item.state for item in result.coverage}
        assert states["issuer-c"] == "NOT_RUN"


    def test_conflicting_nct_records_are_quarantined_across_issuer_searches(self):
        issuers = (
            Issuer("issuer-a", "Alpha Bio", "US"),
            Issuer("issuer-b", "Beta Bio", "US"),
        )
        client = FakeClinicalClient({
            "issuer-a": ((study("NCT00000004", "Alpha Bio", "Original title"),), (), ()),
            "issuer-b": ((study("NCT00000004", "Beta Bio", "Changed title"),), (), ()),
        })
        result = enrich_issuers_with_clinical_trials(issuers, client)
        assert result.studies == ()
        assert result.sponsor_matches == ()
        assert result.conflicted_study_ids == ("NCT00000004",)


    def test_invalid_limits_and_duplicate_issuer_ids_are_rejected(self):
        client = FakeClinicalClient()
        issuer = Issuer("issuer-a", "Example Bio", "US")
        with self.assertRaises(ValueError):
            enrich_issuers_with_clinical_trials((issuer,), client, max_issuers=0)
        with self.assertRaises(ValueError):
            enrich_issuers_with_clinical_trials((issuer, issuer), client)
