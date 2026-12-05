from datetime import date
from decimal import Decimal

import pytest

from v36.models import FinancialFact
from v36.store import V36Store


def fact():
    return FinancialFact(
        Decimal("100"), "USD", date(2025, 12, 31),
        "https://issuer.example/report", "SEC",
        date(2026, 2, 1), "cash", True,
    )


@pytest.mark.parametrize("issuer_id", [None, 1, "", "  "])
def test_save_financial_fact_rejects_invalid_issuer_id(tmp_path, issuer_id):
    store = V36Store(tmp_path / "invalid-issuer.sqlite")
    try:
        with pytest.raises(ValueError, match="issuer ID"):
            store.save_financial_fact(issuer_id, "cash", fact())
    finally:
        store.close()


@pytest.mark.parametrize("concept", [None, 1, "", "  "])
def test_save_financial_fact_rejects_invalid_concept(tmp_path, concept):
    store = V36Store(tmp_path / "invalid-concept.sqlite")
    try:
        with pytest.raises(ValueError, match="concept"):
            store.save_financial_fact("issuer-1", concept, fact())
    finally:
        store.close()


def test_save_financial_fact_checks_fact_type_before_identity(tmp_path):
    store = V36Store(tmp_path / "invalid-fact.sqlite")
    try:
        with pytest.raises(TypeError, match="FinancialFact"):
            store.save_financial_fact(None, "cash", object())
    finally:
        store.close()
