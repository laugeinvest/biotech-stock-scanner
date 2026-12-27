import pytest
from datetime import date, datetime
from decimal import Decimal
from v36.models import FinancialFact, DilutionInstrument

def test_financial_fact_requires_provenance():
    with pytest.raises(ValueError):
        FinancialFact(Decimal("10"),"USD",date(2026,3,31),"","",date(2026,4,1))

def test_negative_warrant_quantity_rejected():
    with pytest.raises(ValueError):
        DilutionInstrument("warrant",-1,Decimal("1"),"USD",None,"https://example.org/warrant")


def test_signal_rejects_nonfinite_confidence_and_value():
    from v36.models import Signal, EvidenceLevel
    with pytest.raises(ValueError):
        Signal("clinical",50,"POSITIVE",EvidenceLevel.VERIFIED,float("nan"))
    with pytest.raises(ValueError):
        Signal("clinical",float("inf"),"POSITIVE",EvidenceLevel.VERIFIED,.8)

def test_intelligence_card_rejects_nonfinite_scores_and_coverage():
    from v36.models import IntelligenceCard
    with pytest.raises(ValueError):
        IntelligenceCard("issuer","ABC","2026-01-01",float("nan"),None,.8,.8)
    with pytest.raises(ValueError):
        IntelligenceCard("issuer","ABC","2026-01-01",None,None,.8,float("inf"))

def test_financial_fact_rejects_nonfinite_decimal():
    with pytest.raises(ValueError):
        FinancialFact(Decimal("NaN"),"USD",date(2026,3,31),"https://example.org","test",date(2026,4,1))

def test_dilution_instrument_rejects_nonfinite_strike():
    with pytest.raises(ValueError):
        DilutionInstrument("warrant",1,Decimal("Infinity"),"USD",None,"https://example.org/warrant")

def test_financial_fact_requires_decimal_and_real_dates():
    with pytest.raises(ValueError):
        FinancialFact(10.0, "USD", date(2026, 3, 31),
                      "https://example.org", "test", date(2026, 4, 1))
    with pytest.raises(ValueError):
        FinancialFact(Decimal("10"), "USD", "2026-03-31",
                      "https://example.org", "test", date(2026, 4, 1))


def test_financial_fact_verification_flag_must_be_boolean():
    with pytest.raises(ValueError):
        FinancialFact(Decimal("10"), "USD", date(2026, 3, 31),
                      "https://example.org", "test", date(2026, 4, 1),
                      verified=1)


def test_dilution_instrument_accepts_valid_expiry_date():
    instrument = DilutionInstrument(
        "warrant", 100, Decimal("1.25"), "USD", date(2028, 12, 31),
        "https://example.org/warrant"
    )
    assert instrument.expiry == date(2028, 12, 31)


def test_dilution_instrument_accepts_unknown_expiry():
    instrument = DilutionInstrument(
        "warrant", 100, Decimal("1.25"), "USD", None,
        "https://example.org/warrant"
    )
    assert instrument.expiry is None


@pytest.mark.parametrize("expiry", ["2028-12-31", datetime(2028, 12, 31)])
def test_dilution_instrument_rejects_non_date_expiry(expiry):
    with pytest.raises(ValueError, match="expiry must be a calendar date or None"):
        DilutionInstrument(
            "warrant", 100, Decimal("1.25"), "USD", expiry,
            "https://example.org/warrant"
        )
