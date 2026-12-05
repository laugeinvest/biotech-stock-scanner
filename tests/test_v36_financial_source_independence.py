from datetime import date
from decimal import Decimal

from v36.financial_reconciliation import (
    FinancialFactObservation,
    reconcile_financial_facts,
)
from v36.models import FinancialFact


def observation(source_name, source_url):
    fact = FinancialFact(
        Decimal("100"), "USD", date(2025, 12, 31),
        source_url, source_name, date(2026, 2, 1), "cash", True,
    )
    return FinancialFactObservation("issuer-1", "cash", fact)


def test_same_source_label_at_different_urls_is_not_independent_corroboration():
    result = reconcile_financial_facts(
        (
            observation("Same regulator", "https://source.example/a"),
            observation("Same regulator", "https://source.example/b"),
        ),
        "issuer-1", "cash",
    )
    assert result.status == "SINGLE_SOURCE"
    assert result.independent_source_count == 1


def test_different_source_labels_at_same_url_are_not_independent_corroboration():
    result = reconcile_financial_facts(
        (
            observation("Publisher A", "https://source.example/report"),
            observation("Publisher B", "https://source.example/report"),
        ),
        "issuer-1", "cash",
    )
    assert result.status == "SINGLE_SOURCE"
    assert result.independent_source_count == 1


def test_distinct_source_labels_and_urls_can_be_corroborating():
    result = reconcile_financial_facts(
        (
            observation("Regulator A", "https://a.example/report"),
            observation("Regulator B", "https://b.example/report"),
        ),
        "issuer-1", "cash",
    )
    assert result.status == "CORROBORATED"
    assert result.independent_source_count == 2



def test_corroborating_source_count_does_not_promote_unverified_observations():
    first = observation("Regulator A", "https://a.example/report")
    second = observation("Regulator B", "https://b.example/report")
    from dataclasses import replace
    second = replace(second, fact=replace(second.fact, verified=False))
    result = reconcile_financial_facts(
        (first, second), "issuer-1", "cash"
    )
    assert result.status == "CORROBORATED"
    assert result.independent_source_count == 2
    assert result.all_observations_verified is False
    assert "unverified" in result.warning



def test_conflicting_values_use_conservative_independent_source_count():
    first = observation("Same regulator", "https://source.example/a")
    second = observation("Same regulator", "https://source.example/b")
    from dataclasses import replace
    second = replace(second, fact=replace(second.fact, value=Decimal("101")))
    result = reconcile_financial_facts(
        (first, second), "issuer-1", "cash"
    )
    assert result.status == "CONFLICTING_VALUES"
    assert result.independent_source_count == 1


def test_reconciliation_rejects_observations_for_another_issuer_or_concept():
    import pytest
    from dataclasses import replace
    row = observation("Regulator A", "https://a.example/report")
    with pytest.raises(ValueError, match="requested issuer and concept"):
        reconcile_financial_facts(
            (replace(row, issuer_id="issuer-2"),), "issuer-1", "cash"
        )
    with pytest.raises(ValueError, match="requested issuer and concept"):
        reconcile_financial_facts(
            (replace(row, concept="revenue"),), "issuer-1", "cash"
        )
