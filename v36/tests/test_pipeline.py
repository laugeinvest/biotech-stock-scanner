import unittest
from datetime import date

from v36.pipeline import run_universe_scan


def sector(source="clinicaltrials.gov"):
    return {
        "kind": "clinical_pipeline",
        "source_name": "ClinicalTrials.gov",
        "source_url": "https://clinicaltrials.gov/",
        "independent_source": source,
        "detail": "A listed clinical pipeline asset",
    }


def evidence(field):
    return {
        "field": field,
        "source_name": "Official filing",
        "source_url": "https://www.sec.gov/Archives/example",
        "independent_source": "filing-" + field,
        "detail": "Source-backed field",
        "verified": True,
    }


class UniversePipelineTests(unittest.TestCase):
    def test_runs_multiple_issuers_and_reports_summary(self):
        payload = {
            "issuers": [
                {"issuer_id": "LEI:ONE", "legal_name": "Alpha Therapeutics Inc.",
                 "sector_signals": [sector()], "evidence": [evidence(x) for x in
                 ("identity", "sector", "clinical", "financial", "dilution")]},
                {"issuer_id": "LEI:TWO", "legal_name": "Beta Therapeutics Inc.",
                 "sector_signals": [], "evidence": [evidence("identity")]},
            ],
            "trials": [{
                "nct_id": "NCT01234567", "title": "Alpha trial",
                "sponsor_name": "Alpha Therapeutics",
                "source_url": "https://clinicaltrials.gov/study/NCT01234567",
            }],
        }
        report = run_universe_scan(payload, date(2026, 12, 4))
        self.assertEqual(report["issuer_count"], 2)
        self.assertEqual(report["trial_record_count"], 1)
        self.assertEqual(report["readiness_counts"]["RESEARCH_READY"], 1)
        self.assertEqual(report["profiles"][0]["trial_candidates"][0]["match_status"],
                         "NAME_MATCH_REVIEW")

    def test_ambiguous_sponsor_is_not_attached_to_either_issuer(self):
        payload = {
            "issuers": [
                {"issuer_id": "LEI:ONE", "legal_name": "Example Therapeutics Inc.",
                 "sector_signals": [sector()], "evidence": []},
                {"issuer_id": "LEI:TWO", "legal_name": "Example Therapeutics LLC",
                 "sector_signals": [sector("other-registry")], "evidence": []},
            ],
            "trials": [{
                "nct_id": "NCT01234567", "title": "Shared-name trial",
                "sponsor_name": "Example Therapeutics",
                "source_url": "https://clinicaltrials.gov/study/NCT01234567",
            }],
        }
        report = run_universe_scan(payload, date(2026, 12, 4))
        self.assertEqual(report["trial_link_status_counts"]["AMBIGUOUS"], 1)
        self.assertEqual(len(report["unassigned_or_ambiguous_trials"]), 1)
        self.assertTrue(all(not p["trial_candidates"] for p in report["profiles"]))

    def test_dilution_is_attached_to_issuer_and_unknown_is_not_zero(self):
        payload = {
            "issuers": [{
                "issuer_id": "LEI:ONE", "legal_name": "Alpha Therapeutics",
                "sector_signals": [sector()], "evidence": [],
                "basic_shares": 1_000_000,
                "dilution_instruments": [{
                    "instrument_id": "CONV-1", "instrument_type": "CONVERTIBLE",
                    "source_url": "https://www.sec.gov/Archives/example",
                    "shares_if_converted": None,
                }],
            }],
            "trials": [],
        }
        report = run_universe_scan(payload, date(2026, 12, 4))
        dilution = report["dilution"]["LEI:ONE"]
        self.assertIsNone(dilution["fully_diluted_shares"])
        self.assertFalse(dilution["complete"])
        self.assertEqual(dilution["unresolved_instruments"], ["CONV-1"])

    def test_rejects_duplicate_issuer_identity(self):
        payload = {"issuers": [
            {"issuer_id": "LEI:ONE", "legal_name": "Alpha", "sector_signals": [], "evidence": []},
            {"issuer_id": "LEI:ONE", "legal_name": "Alpha Duplicate", "sector_signals": [], "evidence": []},
        ], "trials": []}
        with self.assertRaises(ValueError):
            run_universe_scan(payload, date(2026, 12, 4))

    def test_rejects_missing_issuer_universe(self):
        with self.assertRaises(ValueError):
            run_universe_scan({"issuers": [], "trials": []}, date(2026, 12, 4))

    def test_cash_runway_is_integrated_in_issuer_report(self):
        payload = {
            "issuers": [{
                "issuer_id": "LEI:CASH", "legal_name": "Cash Biotech Ltd",
                "sector_signals": [sector()], "evidence": [],
                "cash_runway": {
                    "cash_balance": 12_000_000,
                    "currency": "USD",
                    "cash_as_of": "2026-09-30",
                    "operating_cash_flow": -9_000_000,
                    "operating_period_months": 9,
                    "cash_source_url": "https://www.sec.gov/Archives/cash",
                    "burn_source_url": "https://www.sec.gov/Archives/cashflow",
                    "cash_verified": True,
                    "burn_verified": True,
                },
            }],
            "trials": [],
        }
        report = run_universe_scan(payload, date(2026, 12, 5))
        runway = report["cash_runway"]["LEI:CASH"]
        self.assertEqual(runway["status"], "CALCULATED")
        self.assertEqual(runway["runway_months"], 12)

    def test_unverified_cash_runway_remains_unknown_in_pipeline(self):
        payload = {
            "issuers": [{
                "issuer_id": "LEI:UNKNOWN", "legal_name": "Unknown Biotech Ltd",
                "sector_signals": [sector()], "evidence": [],
                "cash_runway": {
                    "cash_balance": 12_000_000,
                    "currency": "USD",
                    "cash_as_of": "2026-09-30",
                    "operating_cash_flow": -9_000_000,
                    "operating_period_months": 9,
                    "cash_source_url": "https://www.sec.gov/Archives/cash",
                    "burn_source_url": "https://www.sec.gov/Archives/cashflow",
                    "cash_verified": False,
                    "burn_verified": True,
                },
            }],
            "trials": [],
        }
        report = run_universe_scan(payload, date(2026, 12, 5))
        runway = report["cash_runway"]["LEI:UNKNOWN"]
        self.assertEqual(runway["status"], "UNVERIFIED")
        self.assertIsNone(runway["runway_months"])


if __name__ == "__main__":
    unittest.main()
