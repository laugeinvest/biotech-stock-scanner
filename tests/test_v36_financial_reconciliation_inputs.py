from datetime import date
from decimal import Decimal

import pytest

from v36.financial_reconciliation import (
    FinancialFactObservation,
    reconcile_financial_facts,
)
from v36.models import FinancialFact


def _fact():
    return FinancialFact(
        Decimal("100"), "USD", date(2025, 12, 31),
        "https://issuer.example/report", "SEC",
        date(2026, 2, 1), "cash", True,
    )


@pytest.mark.parametrize("issuer_id,concept", [
    ("", "cash"), ("  ", "cash"), ("issuer-1", ""), ("issuer-1", "  "),
    (None, "cash"), ("issuer-1", None),
])
def test_reconciliation_rejects_missing_or_non_string_identity(issuer_id, concept):
    with pytest.raises(ValueError):
        reconcile_financial_facts((), issuer_id, concept)


def test_reconciliation_requires_collection_of_typed_observations():
    with pytest.raises(TypeError, match="tuple or list"):
        reconcile_financial_facts(iter(()), "issuer-1", "cash")
    with pytest.raises(TypeError, match="FinancialFactObservation"):
        reconcile_financial_facts((object(),), "issuer-1", "cash")


def test_reconciliation_rejects_malformed_observation_fields():
    with pytest.raises(ValueError, match="issuer, concept and typed fact"):
        reconcile_financial_facts(
            (FinancialFactObservation("", "cash", _fact()),),
            "issuer-1", "cash",
        )
    with pytest.raises(ValueError, match="issuer, concept and typed fact"):
        reconcile_financial_facts(
            (FinancialFactObservation("issuer-1", "cash", object()),),
            "issuer-1", "cash",
        )


def test_reconciliation_filters_other_issuers_and_concepts():
    rows = (
        FinancialFactObservation("issuer-1", "cash", _fact()),
        FinancialFactObservation("issuer-2", "cash", _fact()),
        FinancialFactObservation("issuer-1", "revenue", _fact()),
    )
    result = reconcile_financial_facts(rows, "issuer-1", "cash")
    assert result.observation_count == 1
    assert result.value == Decimal("100")
