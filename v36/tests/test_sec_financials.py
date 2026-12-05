import unittest

from v36.sec_financials import extract_financial_snapshot


def fact(val, filed, start=None, end="2026-09-30", form="10-Q", accn="0000000000-26-000001"):
    item = {"val": val, "filed": filed, "end": end, "form": form, "accn": accn}
    if start:
        item["start"] = start
    return item


class SecFinancialExtractionTests(unittest.TestCase):
    def payload(self):
        return {
            "cik": "78003",
            "entityName": "Example Biopharma Inc.",
            "facts": {
                "us-gaap": {
                    "CashAndCashEquivalentsAtCarryingValue": {
                        "units": {"USD": [fact(125000000, "2026-11-05")]}
                    },
                    "NetCashProvidedByUsedInOperatingActivities": {
                        "units": {"USD": [fact(-30000000, "2026-11-05",
                            start="2026-07-01")]}
                    },
                }
            },
        }

    def test_extracts_matched_quarterly_cash_and_burn(self):
        result = extract_financial_snapshot(self.payload())
        self.assertEqual(result.cik, "0000078003")
        self.assertEqual(result.cash.value, 125000000)
        self.assertEqual(result.operating_cash_flow.value, -30000000)
        self.assertEqual(result.period_months, 3)
        self.assertEqual(result.status, "EXTRACTED_REQUIRES_VALIDATION")

    def test_rejects_ytd_six_month_cash_flow(self):
        data = self.payload()
        data["facts"]["us-gaap"]["NetCashProvidedByUsedInOperatingActivities"]["units"]["USD"] = [
            fact(-60000000, "2026-11-05", start="2026-04-01")
        ]
        with self.assertRaises(LookupError):
            extract_financial_snapshot(data)

    def test_rejects_mismatched_accession(self):
        data = self.payload()
        data["facts"]["us-gaap"]["NetCashProvidedByUsedInOperatingActivities"]["units"]["USD"] = [
            fact(-30000000, "2026-11-05", start="2026-07-01",
                 accn="0000000000-26-000002")
        ]
        with self.assertRaises(LookupError):
            extract_financial_snapshot(data)

    def test_rejects_mixed_currency(self):
        data = self.payload()
        data["facts"]["us-gaap"]["CashAndCashEquivalentsAtCarryingValue"]["units"] = {
            "EUR": [fact(100000000, "2026-11-05")]
        }
        with self.assertRaises(LookupError):
            extract_financial_snapshot(data)

    def test_rejects_invalid_companyfacts_payload(self):
        with self.assertRaises(ValueError):
            extract_financial_snapshot({"cik": "abc", "facts": {}})

    def test_ignores_custom_taxonomy_and_unapproved_forms(self):
        data = self.payload()
        data["facts"]["us-gaap"]["CashAndCashEquivalentsAtCarryingValue"]["units"]["USD"][0]["form"] = "8-K"
        with self.assertRaises(LookupError):
            extract_financial_snapshot(data)


if __name__ == "__main__":
    unittest.main()



class SecFreshnessTests(unittest.TestCase):
    def test_detects_older_facts_when_newer_periodic_filing_exists(self):
        from v36.sec_financials import assess_snapshot_freshness
        data = SecFinancialExtractionTests().payload()
        snapshot = extract_financial_snapshot(data)
        submissions = {
            "filings": {"recent": {
                "form": ["10-Q", "8-K"],
                "filingDate": ["2026-11-05", "2026-11-10"],
                "accessionNumber": ["0000000000-26-000001", "0000000000-26-000002"],
                "reportDate": ["2026-09-30", "2026-11-10"],
            }}
        }
        result = assess_snapshot_freshness(snapshot, submissions)
        self.assertEqual(result["status"], "STALE_SUPPORTED_FACTS")
        self.assertEqual(result["latest_periodic_filing_date"], "2026-11-05")

    def test_accepts_snapshot_from_latest_periodic_filing(self):
        from v36.sec_financials import assess_snapshot_freshness
        data = SecFinancialExtractionTests().payload()
        snapshot = extract_financial_snapshot(data)
        submissions = {
            "filings": {"recent": {
                "form": ["10-Q"],
                "filingDate": ["2026-11-05"],
                "accessionNumber": ["0000000000-26-000001"],
                "reportDate": ["2026-09-30"],
            }}
        }
        self.assertEqual(assess_snapshot_freshness(snapshot, submissions)["status"],
                         "LATEST_PERIODIC_FILING")
