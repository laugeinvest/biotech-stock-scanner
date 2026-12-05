from datetime import date
from decimal import Decimal
from dataclasses import replace

from v36.financial_reconciliation import (
    FinancialFactObservation,
    reconcile_financial_facts,
)
from v36.models import FinancialFact


def observation(source_name, source_url, independence_group=None):
    fact = FinancialFact(
        Decimal("100"), "USD", date(2025, 12, 31),
        source_url, source_name, date(2026, 2, 1), "cash", True,
    )
    return FinancialFactObservation(
        "issuer-1", "cash", fact, independence_group
    )


def test_same_source_label_at_different_urls_is_not_independent_corroboration():
    result = reconcile_financial_facts(
        (
            observation("Same regulator", "https://source.example/a", "same-underlying-source"),
            observation("Same regulator", "https://source.example/b", "same-underlying-source"),
        ),
        "issuer-1", "cash",
    )
    assert result.status == "SINGLE_SOURCE"
    assert result.independent_source_count == 0


def test_different_source_labels_at_same_url_do_not_prove_independence():
    result = reconcile_financial_facts(
        (
            observation("Publisher A", "https://source.example/report", "same-underlying-source"),
            observation("Publisher B", "https://source.example/report", "same-underlying-source"),
        ),
        "issuer-1", "cash",
    )
    assert result.status == "SINGLE_SOURCE"
    assert result.independent_source_count == 0


def test_distinct_explicit_evidence_groups_can_be_corroborating():
    result = reconcile_financial_facts(
        (
            observation("Regulator A", "https://a.example/report", "regulator-record"),
            observation("Bank confirmation", "https://b.example/report", "bank-confirmation"),
        ),
        "issuer-1", "cash",
    )
    assert result.status == "CORROBORATED"
    assert result.independent_source_count == 2


def test_corroborating_source_count_does_not_promote_unverified_observations():
    first = observation("Regulator A", "https://a.example/report", "regulator-record")
    second = observation("Auditor B", "https://b.example/report", "auditor-confirmation")
    second = replace(second, fact=replace(second.fact, verified=False))
    result = reconcile_financial_facts((first, second), "issuer-1", "cash")
    assert result.status == "CORROBORATED"
    assert result.independent_source_count == 2
    assert result.all_observations_verified is False
    assert "unverified" in result.warning


def test_conflicting_values_use_only_explicit_independent_source_count():
    first = observation("Same regulator", "https://source.example/a", "same-underlying-source")
    second = observation("Same regulator", "https://source.example/b", "same-underlying-source")
    second = replace(second, fact=replace(second.fact, value=Decimal("101")))
    result = reconcile_financial_facts((first, second), "issuer-1", "cash")
    assert result.status == "CONFLICTING_VALUES"
    assert result.independent_source_count == 0
