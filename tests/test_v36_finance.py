from datetime import date
from decimal import Decimal
from v36.models import FinancialFact
from v36.finance import calculate_runway

def fact(value, currency="USD", unit="cash_flow", verified=True, day=31):
    return FinancialFact(Decimal(value), currency, date(2026, 3, day), "https://example.org/filing", "test filing", date(2026, 4, 1), unit, verified)

def test_runway_uses_average_quarterly_burn():
    cash=FinancialFact(Decimal("120"), "USD", date(2026,3,31), "https://example.org/cash", "filing", date(2026,4,1), "cash", True)
    result=calculate_runway(cash,[fact("-30"),fact("-30")])
    assert result.status == "ESTIMATED" and result.months == Decimal("12.0")

def test_missing_cash_is_unknown():
    assert calculate_runway(None,[fact("-30")]).status == "UNKNOWN"

def test_currency_mismatch_is_not_calculated():
    cash=FinancialFact(Decimal("100"), "USD", date(2026,3,31), "https://example.org/cash", "filing", date(2026,4,1), "cash", True)
    assert calculate_runway(cash,[fact("-30","AUD")]).status == "INCOMPARABLE"

def test_positive_cashflow_is_cash_generative():
    cash=FinancialFact(Decimal("100"), "USD", date(2026,3,31), "https://example.org/cash", "filing", date(2026,4,1), "cash", True)
    assert calculate_runway(cash,[fact("5")]).status == "CASH_GENERATIVE"
