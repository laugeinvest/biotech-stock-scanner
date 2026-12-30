from types import SimpleNamespace

import pytest

from v36.sec_biotech_report import _candidate_source_coverage


def _row(**overrides):
    values = {
        "verified_evidence_types": ("PIPELINE_DISCLOSURE",),
        "independent_verified_sources": 1,
        "companyfacts_count": 12,
        "recent_filings": ({"form": "10-Q"},),
        "cash_runway": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    "clinical_state",
    ["PARTIAL", "FAILED", "NOT_RUN", "UNKNOWN", "NOT_ATTEMPTED"],
)
def test_incomplete_clinical_trials_states_do_not_count_as_source_coverage(clinical_state):
    coverage = _candidate_source_coverage(_row(), clinical_state)

    assert coverage["components"]["clinical_trials_source"] is False
    assert coverage["available_domains"] == 3
    assert coverage["total_domains"] == 7


@pytest.mark.parametrize("clinical_state", ["SUCCESS", "COMPLETE"])
def test_only_complete_clinical_trials_states_count_as_source_coverage(clinical_state):
    coverage = _candidate_source_coverage(_row(), clinical_state)

    assert coverage["components"]["clinical_trials_source"] is True
    assert coverage["available_domains"] == 3
    assert coverage["total_domains"] == 7


def test_industry_classification_alone_does_not_count_as_biotech_evidence_coverage():
    coverage = _candidate_source_coverage(
        _row(verified_evidence_types=("INDUSTRY_CLASSIFICATION",)),
        "SUCCESS",
    )

    assert coverage["components"]["biotech_evidence"] is False
    assert coverage["components"]["clinical_trials_source"] is True
    assert coverage["available_domains"] == 4
