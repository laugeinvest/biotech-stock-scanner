from datetime import date
from decimal import Decimal
from v36.models import FinancialFact
from v36.finance import calculate_runway

def fact(value, currency="USD", unit="cash_flow", verified=True, day=31):
    return FinancialFact(Decimal(value), currency, date(2026, 3, day), "https://example.org/filing", "test filing", date(2026, 4, 1), unit, verified)

def cash(value="120", unit="cash"):
    return FinancialFact(Decimal(value), "USD", date(2026,3,31), "https://example.org/cash", "filing", date(2026,4,1), unit, True)

def test_runway_uses_average_quarterly_burn():
    result=calculate_runway(cash(),[fact("-30",day=31),fact("-30",day=30)])
    assert result.status == "ESTIMATED" and result.months == Decimal("12.0")

def test_missing_cash_is_unknown():
    assert calculate_runway(None,[fact("-30")]).status == "UNKNOWN"

def test_currency_mismatch_is_not_calculated():
    burn=fact("-30","AUD")
    assert calculate_runway(cash(),[burn]).status == "INCOMPARABLE"

def test_positive_cashflow_is_cash_generative():
    assert calculate_runway(cash(),[fact("5")]).status == "CASH_GENERATIVE"

def test_wrong_cash_unit_is_incomparable():
    assert calculate_runway(cash(unit="cash_flow"),[fact("-30")]).status == "INCOMPARABLE"

def test_duplicate_periods_are_not_double_counted():
    one=fact("-30",day=31)
    duplicate=fact("-30",day=31)
    result=calculate_runway(cash(),[one,duplicate])
    assert result.status == "INCOMPARABLE"
    assert result.months is None


def test_financial_fact_rejects_unknown_currency_code():
    import pytest
    with pytest.raises(ValueError,match="ISO 4217"):
        FinancialFact(Decimal("10"),"ZZZ",date(2026,3,31),
            "https://example.org/filing","test filing",date(2026,4,1),"cash",True)


def test_financial_fact_rejects_non_https_source():
    import pytest
    with pytest.raises(ValueError,match="HTTPS"):
        FinancialFact(Decimal("10"),"USD",date(2026,3,31),
            "http://example.org/filing","test filing",date(2026,4,1),"cash",True)
