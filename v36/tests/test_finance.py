import unittest
from datetime import date
from decimal import Decimal

from v36.finance import calculate_runway
from v36.models import FinancialFact


def fact(value, currency="USD", period_end=date(2026, 3, 31),
         unit="cash_flow", verified=True, source_name="Issuer filing"):
    return FinancialFact(
        value=Decimal(str(value)),
        currency=currency,
        period_end=period_end,
        source_url="https://issuer.example/filing",
        source_name=source_name,
        retrieved_at=date(2026, 4, 15),
        unit=unit,
        verified=verified,
    )


class RunwayCalculationTests(unittest.TestCase):
    def setUp(self):
        self.cash = fact(
            "12000000", period_end=date(2026, 3, 31),
            unit="cash", source_name="Balance sheet",
        )

    def test_missing_cash_is_unknown(self):
        result = calculate_runway(None, (fact("-3000000"),))
        self.assertEqual(result.status, "UNKNOWN")
        self.assertIsNone(result.months)

    def test_unverified_cash_is_not_used(self):
        cash = fact("12000000", unit="cash", verified=False)
        result = calculate_runway(cash, (fact("-3000000"),))
        self.assertEqual(result.status, "UNVERIFIED")
        self.assertIsNone(result.months)

    def test_cash_must_have_cash_unit(self):
        cash = fact("12000000", unit="currency")
        result = calculate_runway(cash, (fact("-3000000"),))
        self.assertEqual(result.status, "INCOMPARABLE")

    def test_missing_burn_history_is_unknown(self):
        result = calculate_runway(self.cash, ())
        self.assertEqual(result.status, "UNKNOWN")
        self.assertIsNone(result.months)

    def test_unverified_burn_is_not_used(self):
        result = calculate_runway(self.cash, (fact("-3000000", verified=False),))
        self.assertEqual(result.status, "UNVERIFIED")
        self.assertIsNone(result.months)

    def test_currency_mismatch_is_incomparable(self):
        result = calculate_runway(self.cash, (fact("-3000000", currency="EUR"),))
        self.assertEqual(result.status, "INCOMPARABLE")
        self.assertIsNone(result.months)

    def test_burn_period_after_cash_date_is_incomparable(self):
        result = calculate_runway(
            self.cash,
            (fact("-3000000", period_end=date(2026, 6, 30)),),
        )
        self.assertEqual(result.status, "INCOMPARABLE")

    def test_duplicate_burn_periods_are_not_double_counted(self):
        rows = (
            fact("-3000000", period_end=date(2025, 12, 31)),
            fact("-4000000", period_end=date(2025, 12, 31)),
        )
        result = calculate_runway(self.cash, rows)
        self.assertEqual(result.status, "INCOMPARABLE")
        self.assertIsNone(result.months)

    def test_non_negative_average_cash_flow_is_cash_generative(self):
        result = calculate_runway(
            self.cash,
            (
                fact("1000000", period_end=date(2025, 12, 31)),
                fact("2000000", period_end=date(2026, 3, 31)),
            ),
        )
        self.assertEqual(result.status, "CASH_GENERATIVE")
        self.assertIsNone(result.months)

    def test_runway_uses_average_supplied_quarterly_burn(self):
        result = calculate_runway(
            self.cash,
            (
                fact("-3000000", period_end=date(2025, 12, 31)),
                fact("-3000000", period_end=date(2026, 3, 31)),
            ),
        )
        self.assertEqual(result.status, "ESTIMATED")
        self.assertEqual(result.months, Decimal("12.0"))
        self.assertEqual(result.cash_currency, "USD")


if __name__ == "__main__":
    unittest.main()
