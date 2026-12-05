import unittest
from datetime import date

from v36.financials import CashRunwayInput, calculate_cash_runway


AS_OF = date(2026, 12, 5)


def sample(**overrides):
    values = {
        "cash_balance": 12_000_000,
        "currency": "USD",
        "cash_as_of": date(2026, 9, 30),
        "operating_cash_flow": -9_000_000,
        "operating_period_months": 9,
        "cash_source_url": "https://www.sec.gov/Archives/cash",
        "burn_source_url": "https://www.sec.gov/Archives/cashflow",
        "cash_verified": True,
        "burn_verified": True,
    }
    values.update(overrides)
    return CashRunwayInput(**values)


class CashRunwayTests(unittest.TestCase):
    def test_calculates_monthly_burn_and_runway(self):
        result = calculate_cash_runway(sample(), AS_OF)
        self.assertEqual(result.status, "CALCULATED")
        self.assertEqual(result.monthly_burn, 1_000_000)
        self.assertEqual(result.runway_months, 12)

    def test_unverified_cash_is_unknown_not_zero(self):
        result = calculate_cash_runway(sample(cash_verified=False), AS_OF)
        self.assertEqual(result.status, "UNVERIFIED")
        self.assertIsNone(result.cash_balance)
        self.assertIsNone(result.runway_months)
        self.assertIn("CASH_NOT_VERIFIED", result.warnings)

    def test_unverified_burn_is_unknown_not_zero(self):
        result = calculate_cash_runway(sample(burn_verified=False), AS_OF)
        self.assertEqual(result.status, "UNVERIFIED")
        self.assertIsNone(result.runway_months)

    def test_cash_generating_company_has_no_finite_runway_estimate(self):
        result = calculate_cash_runway(sample(operating_cash_flow=2_000_000), AS_OF)
        self.assertEqual(result.status, "CASH_GENERATIVE")
        self.assertIsNone(result.runway_months)

    def test_zero_cash_is_reported_explicitly(self):
        result = calculate_cash_runway(sample(cash_balance=0), AS_OF)
        self.assertEqual(result.status, "ZERO_CASH")
        self.assertEqual(result.runway_months, 0)

    def test_invalid_or_insecure_source_is_not_used(self):
        result = calculate_cash_runway(sample(cash_source_url="https://"), AS_OF)
        self.assertEqual(result.status, "UNVERIFIED")
        self.assertIn("CASH_SOURCE_URL_INVALID", result.warnings)

    def test_rejects_mixed_or_invalid_currency_code(self):
        with self.assertRaises(ValueError):
            calculate_cash_runway(sample(currency="US"), AS_OF)

    def test_rejects_cash_date_after_scan_date(self):
        with self.assertRaises(ValueError):
            calculate_cash_runway(sample(cash_as_of=date(2026, 12, 6)), AS_OF)

    def test_rejects_non_positive_reporting_period(self):
        with self.assertRaises(ValueError):
            calculate_cash_runway(sample(operating_period_months=0), AS_OF)


if __name__ == "__main__":
    unittest.main()
