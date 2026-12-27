from datetime import datetime, timezone
from decimal import Decimal

from v36.sec_financial_signals import build_sec_financial_signals
from v36.sec_xbrl import SecXbrlFact


def _facts(cfo=Decimal("100"), capex=Decimal("20")):
    periods = (
        ("2025-01-01", "2025-03-31"),
        ("2025-04-01", "2025-06-29"),
        ("2025-06-30", "2025-09-27"),
        ("2025-09-28", "2025-12-27"),
    )
    rows = []
    for index, (start, end) in enumerate(periods, 1):
        accession = f"0000000001-25-00000{index}"
        url = f"https://www.sec.gov/Archives/edgar/data/1/{accession}/x.htm"
        for concept, value in (
            ("NetCashProvidedByUsedInOperatingActivities", cfo),
            ("PaymentsToAcquirePropertyPlantAndEquipment", capex),
        ):
            rows.append(SecXbrlFact(
                cik="0000000001", taxonomy="us-gaap", concept=concept,
                label=concept, value=value, unit="USD", start=start, end=end,
                form="10-Q", filed=end, accession_number=accession, frame=None,
                source_url=url,
                retrieved_at=datetime(2026, 12, 24, tzinfo=timezone.utc),
            ))
    return tuple(rows)


def test_production_financial_signal_uses_four_periods_and_is_explicitly_partial():
    signal = build_sec_financial_signals(_facts(), "2026-12-24")
    assert signal is not None
    assert signal.name == "financial_resilience"
    assert signal.value == 100.0
    assert signal.direction == "POSITIVE"
    assert signal.evidence_level.value == "PARTIAL"
    assert len(signal.evidence) == 4
    assert "Sign-only TTM free-cash-flow input" in signal.rationale


def test_negative_ttm_free_cash_flow_produces_negative_partial_signal():
    signal = build_sec_financial_signals(
        _facts(cfo=Decimal("10"), capex=Decimal("20")), "2026-12-24"
    )
    assert signal is not None
    # Scoring inverts NEGATIVE signal values; 100 therefore maps to 0.
    assert signal.value == 100.0
    assert signal.direction == "NEGATIVE"
    assert signal.evidence_level.value == "PARTIAL"


def test_insufficient_periods_remain_unavailable():
    signal = build_sec_financial_signals(_facts()[:2], "2026-12-24")
    assert signal is None


def test_future_filed_facts_are_not_used_for_historical_as_of_date():
    signal = build_sec_financial_signals(_facts(), "2025-06-01")
    assert signal is None


def test_negative_fcf_maps_to_zero_opportunity_not_one_hundred():
    from v36.scoring import build_intelligence_card

    signal = build_sec_financial_signals(
        _facts(cfo=Decimal("10"), capex=Decimal("20")), "2026-12-24"
    )
    card = build_intelligence_card(
        "sec-cik-0000000001", "EXAMPLE", "2026-12-24", [signal], [],
        weights={"financial_resilience": 1.0},
        minimum_coverage=1.0, minimum_confidence=0.6,
    )
    assert card.opportunity_score == 0.0
    assert card.risk_score is None


def test_positive_fcf_maps_to_full_financial_resilience_opportunity():
    from v36.scoring import build_intelligence_card

    signal = build_sec_financial_signals(_facts(), "2026-12-24")
    card = build_intelligence_card(
        "sec-cik-0000000001", "EXAMPLE", "2026-12-24", [signal], [],
        weights={"financial_resilience": 1.0},
        minimum_coverage=1.0, minimum_confidence=0.6,
    )
    assert card.opportunity_score == 100.0


def test_facts_retrieved_after_as_of_are_excluded_from_point_in_time_signal():
    from dataclasses import replace

    future_retrieval = tuple(
        replace(
            fact,
            retrieved_at=datetime(2026, 12, 25, tzinfo=timezone.utc),
        )
        for fact in _facts()
    )

    signal = build_sec_financial_signals(future_retrieval, "2026-12-24")

    assert signal is None
