from datetime import date
from decimal import Decimal

import pytest

from v36.models import FinancialFact
from v36.store import V36Store


def fact(value, source):
    return FinancialFact(
        Decimal(value), "USD", date(2025, 12, 31),
        f"https://{source}.example/report", source,
        date(2026, 2, 1), "cash", True,
    )


def test_financial_fact_batch_persists_all_observations(tmp_path):
    store = V36Store(tmp_path / "facts.sqlite")
    try:
        inserted = store.save_financial_facts(
            "issuer-1",
            (("cash", fact("100", "sec")), ("revenue", fact("200", "issuer"))),
        )
        assert inserted == 2
        assert len(store.financial_fact_rows("issuer-1")) == 2
    finally:
        store.close()


def test_financial_fact_batch_is_idempotent(tmp_path):
    store = V36Store(tmp_path / "facts-idempotent.sqlite")
    batch = (("cash", fact("100", "sec")),)
    try:
        assert store.save_financial_facts("issuer-1", batch) == 1
        assert store.save_financial_facts("issuer-1", batch) == 0
        assert len(store.financial_fact_rows("issuer-1")) == 1
    finally:
        store.close()


def test_financial_fact_batch_validates_every_row_before_writing(tmp_path):
    store = V36Store(tmp_path / "facts-atomic.sqlite")
    try:
        with pytest.raises(TypeError, match="FinancialFact"):
            store.save_financial_facts(
                "issuer-1",
                (("cash", fact("100", "sec")), ("revenue", object())),
            )
        assert store.financial_fact_rows("issuer-1") == []
    finally:
        store.close()


def test_financial_fact_batch_rejects_duplicate_observations(tmp_path):
    store = V36Store(tmp_path / "facts-duplicates.sqlite")
    row = ("cash", fact("100", "sec"))
    try:
        with pytest.raises(ValueError, match="duplicate observations"):
            store.save_financial_facts("issuer-1", (row, row))
        assert store.financial_fact_rows("issuer-1") == []
    finally:
        store.close()


def test_financial_fact_batch_requires_typed_identity_and_collection(tmp_path):
    store = V36Store(tmp_path / "facts-inputs.sqlite")
    try:
        with pytest.raises(ValueError, match="issuer ID"):
            store.save_financial_facts("", ())
        with pytest.raises(TypeError, match="tuple or list"):
            store.save_financial_facts("issuer-1", iter(()))
    finally:
        store.close()
