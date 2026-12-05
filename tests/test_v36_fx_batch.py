from datetime import date
from decimal import Decimal

import pytest

from v36.fx import FxRate
from v36.store import V36Store


def rate(value, source):
    return FxRate(
        "EUR", "USD", Decimal(value), date(2025, 12, 31),
        source, f"https://{source}.example/fx",
        date(2026, 1, 2), True,
    )


def test_fx_batch_persists_multiple_source_observations(tmp_path):
    store = V36Store(tmp_path / "fx.sqlite")
    try:
        inserted = store.save_fx_rates((rate("1.10", "ecb"), rate("1.11", "bank")))
        assert inserted == 2
        assert len(store.fx_rate_rows()) == 2
    finally:
        store.close()


def test_fx_batch_is_idempotent(tmp_path):
    store = V36Store(tmp_path / "fx-idempotent.sqlite")
    batch = (rate("1.10", "ecb"),)
    try:
        assert store.save_fx_rates(batch) == 1
        assert store.save_fx_rates(batch) == 0
        assert len(store.fx_rate_rows()) == 1
    finally:
        store.close()


def test_fx_batch_validates_all_rates_before_writing(tmp_path):
    store = V36Store(tmp_path / "fx-atomic.sqlite")
    try:
        with pytest.raises(TypeError, match="FxRate"):
            store.save_fx_rates((rate("1.10", "ecb"), object()))
        assert store.fx_rate_rows() == []
    finally:
        store.close()


def test_fx_batch_rejects_duplicate_rows_and_non_collections(tmp_path):
    store = V36Store(tmp_path / "fx-inputs.sqlite")
    row = rate("1.10", "ecb")
    try:
        with pytest.raises(ValueError, match="duplicate observations"):
            store.save_fx_rates((row, row))
        with pytest.raises(TypeError, match="tuple or list"):
            store.save_fx_rates(iter(()))
        assert store.fx_rate_rows() == []
    finally:
        store.close()
