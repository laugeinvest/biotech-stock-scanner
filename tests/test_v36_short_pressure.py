from datetime import date, datetime, timezone
import pytest

from v36.short_pressure import (
    BorrowAvailabilityObservation,
    DailyShortVolumeObservation,
    ShortInterestObservation,
    ShortPressureSnapshot,
    short_interest_change_pct,
)


def test_short_interest_metrics_are_position_based_and_optional():
    row = ShortInterestObservation(
        settlement_date=date(2026, 11, 30),
        published_date=date(2026, 12, 9),
        shares_short=182566,
        float_shares=5246150,
        average_daily_volume=182566,
        source_url="https://www.finra.org/finra-data/browse-catalog/short-interest",
    )
    assert row.short_pct_float == pytest.approx(3.4801, rel=1e-3)
    assert row.days_to_cover == pytest.approx(1.0)
    missing = ShortInterestObservation(
        settlement_date=date(2026, 11, 30),
        shares_short=182566,
        source_url="https://www.finra.org/finra-data/browse-catalog/short-interest",
    )
    assert missing.short_pct_float is None
    assert missing.days_to_cover is None


def test_daily_short_volume_is_flow_and_never_added_to_short_interest():
    flow = DailyShortVolumeObservation(
        trade_date=date(2026, 12, 18),
        short_volume=94806,
        total_volume=166225,
        source_url="https://www.finra.org/finra-data/browse-catalog/reg-sho",
        off_exchange_only=True,
    )
    assert flow.short_volume_pct == pytest.approx(57.04, rel=1e-3)
    assert flow.short_volume != 182566
    assert flow.off_exchange_only is True


def test_zero_volume_has_unknown_ratio_not_zero_percent():
    flow = DailyShortVolumeObservation(
        trade_date=date(2026, 12, 18), short_volume=0, total_volume=0,
        source_url="https://www.finra.org/finra-data/browse-catalog/reg-sho",
    )
    assert flow.short_volume_pct is None


def test_borrow_data_requires_timezone_and_keeps_provider_identity():
    row = BorrowAvailabilityObservation(
        observed_at=datetime(2026, 12, 21, 1, 34, tzinfo=timezone.utc),
        borrow_fee_pct=18.58, shares_available=350000,
        source_url="https://www.interactivebrokers.com/",
        provider="Interactive Brokers",
    )
    assert row.borrow_fee_pct == 18.58
    assert row.shares_available == 350000
    with pytest.raises(ValueError):
        BorrowAvailabilityObservation(
            observed_at=datetime(2026, 12, 21, 1, 34),
            borrow_fee_pct=18.58, shares_available=350000,
            source_url="https://www.interactivebrokers.com/",
            provider="Interactive Brokers",
        )


def test_change_requires_later_settlement_and_does_not_divide_by_zero():
    old = ShortInterestObservation(date(2026, 11, 13), 219038, "https://www.finra.org/")
    new = ShortInterestObservation(date(2026, 11, 30), 182566, "https://www.finra.org/")
    assert short_interest_change_pct(old, new) == pytest.approx(-16.65, rel=1e-3)
    zero = ShortInterestObservation(date(2026, 11, 13), 0, "https://www.finra.org/")
    assert short_interest_change_pct(zero, new) is None
    with pytest.raises(ValueError):
        short_interest_change_pct(new, old)


def test_snapshot_rejects_duplicate_or_future_observations():
    row = DailyShortVolumeObservation(
        date(2026, 12, 18), 10, 20, "https://www.finra.org/"
    )
    with pytest.raises(ValueError):
        ShortPressureSnapshot(date(2026, 12, 21), daily_short_volume=(row, row))
    with pytest.raises(ValueError):
        ShortPressureSnapshot(date(2026, 12, 17), daily_short_volume=(row,))


def test_untrusted_or_invalid_values_are_rejected():
    with pytest.raises(ValueError):
        ShortInterestObservation(date(2026, 11, 30), -1, "https://www.finra.org/")
    with pytest.raises(ValueError):
        DailyShortVolumeObservation(date(2026, 12, 18), 21, 20, "https://www.finra.org/")
    with pytest.raises(ValueError):
        ShortInterestObservation(date(2026, 11, 30), 10, "http://example.org/")


def test_multi_session_short_volume_ratio_is_volume_weighted():
    from v36.short_pressure import aggregate_short_volume_ratio_pct

    rows = (
        DailyShortVolumeObservation(date(2026, 12, 17), 10, 100, "https://www.finra.org/"),
        DailyShortVolumeObservation(date(2026, 12, 18), 90, 100, "https://www.finra.org/"),
    )
    assert aggregate_short_volume_ratio_pct(rows) == pytest.approx(50.0)


def test_multi_session_short_volume_ratio_handles_empty_zero_and_duplicates():
    from v36.short_pressure import aggregate_short_volume_ratio_pct

    assert aggregate_short_volume_ratio_pct(()) is None
    zero_rows = (
        DailyShortVolumeObservation(date(2026, 12, 17), 0, 0, "https://www.finra.org/"),
    )
    assert aggregate_short_volume_ratio_pct(zero_rows) is None
    row = DailyShortVolumeObservation(date(2026, 12, 17), 10, 20, "https://www.finra.org/")
    with pytest.raises(ValueError):
        aggregate_short_volume_ratio_pct((row, row))


@pytest.mark.parametrize("invalid_fee", [float("nan"), float("inf"), float("-inf"), True])
def test_borrow_fee_rejects_non_finite_or_boolean_values(invalid_fee):
    with pytest.raises(ValueError):
        BorrowAvailabilityObservation(
            observed_at=datetime(2026, 12, 21, 1, 34, tzinfo=timezone.utc),
            borrow_fee_pct=invalid_fee,
            shares_available=100,
            source_url="https://www.interactivebrokers.com/",
            provider="Interactive Brokers",
        )
