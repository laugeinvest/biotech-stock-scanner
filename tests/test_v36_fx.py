from datetime import date
from decimal import Decimal
import pytest
from v36.models import FinancialFact
from v36.fx import FxRate,convert_financial_fact


def fact(currency="EUR",value="100"):
    return FinancialFact(Decimal(value),currency,date(2025,12,31),
        "https://issuer.example/report","Issuer filing",date(2026,1,3),"cash",False)


def fx(rate="1.10",effective=date(2025,12,31),verified=True,base="EUR",quote="USD"):
    return FxRate(base,quote,Decimal(rate),effective,"Official FX source",
        "https://fx.example/rates",date(2026,1,2),verified)


def test_dated_fx_conversion_preserves_original_unverified_fact():
    source=fact()
    result=convert_financial_fact(source,fx(),"USD")
    assert result.status=="CONVERTED_UNVERIFIED"
    assert result.converted_value==Decimal("110.00")
    assert result.original_fact==source
    assert result.original_fact.currency=="EUR"
    assert result.original_fact.verified is False


def test_fx_conversion_rejects_mismatched_effective_date():
    result=convert_financial_fact(fact(),fx(effective=date(2025,12,30)),"USD")
    assert result.status=="DATE_MISMATCH"
    assert result.converted_value is None


def test_fx_conversion_rejects_unverified_rate():
    result=convert_financial_fact(fact(),fx(verified=False),"USD")
    assert result.status=="UNVERIFIED_RATE"
    assert result.converted_value is None


def test_fx_conversion_rejects_wrong_pair_direction():
    result=convert_financial_fact(fact(),fx(base="USD",quote="EUR"),"USD")
    assert result.status=="INCOMPARABLE"
    assert result.converted_value is None


def test_missing_fx_rate_stays_missing():
    result=convert_financial_fact(fact(),None,"USD")
    assert result.status=="MISSING_RATE"
    assert result.converted_value is None


def test_same_currency_needs_no_fx_rate():
    source=fact("USD","42")
    result=convert_financial_fact(source,None,"USD")
    assert result.status=="UNCHANGED"
    assert result.converted_value==Decimal("42")


def test_fx_rate_rejects_non_positive_values():
    with pytest.raises(ValueError,match="positive"):
        fx(rate="0")


def test_batch_conversion_quarantines_duplicate_same_day_rates():
    from v36.fx import convert_financial_facts
    source=fact()
    rates=(fx("1.10"),fx("1.11"))
    result=convert_financial_facts((source,),rates,"USD")
    assert result[0].status=="AMBIGUOUS_RATE"
    assert result[0].converted_value is None



@pytest.mark.parametrize("source_name,source_url", [
    (None, "https://fx.example/rates"),
    ("", "https://fx.example/rates"),
    ("Official FX", None),
    ("Official FX", "http://fx.example/rates"),
])
def test_fx_rate_rejects_invalid_source_metadata(source_name, source_url):
    with pytest.raises(ValueError):
        FxRate("EUR", "USD", Decimal("1.1"), date(2025, 12, 31),
               source_name, source_url, date(2026, 1, 2), True)


def test_fx_rate_rejects_datetime_instead_of_calendar_date():
    from datetime import datetime
    with pytest.raises(ValueError, match="calendar dates"):
        FxRate("EUR", "USD", Decimal("1.1"), datetime(2025, 12, 31),
               "Official FX", "https://fx.example/rates",
               date(2026, 1, 2), True)


def test_fx_rate_requires_boolean_verification_flag():
    with pytest.raises(ValueError, match="boolean"):
        FxRate("EUR", "USD", Decimal("1.1"), date(2025, 12, 31),
               "Official FX", "https://fx.example/rates",
               date(2026, 1, 2), 1)
