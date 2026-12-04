import tempfile
import unittest
from pathlib import Path

from v35.core import Issuer, Listing, SourceEvidence
from v35.identity import IssuerIdentifiers
from v35.ingest import persist_issuer_records
from v35.store import EvidenceStore
from v35.universe import IssuerRecord


class PersistIssuerRecordsTests(unittest.TestCase):
    def make_record(self, ticker="BIO", exchange="XNAS", share_class="Class A"):
        issuer = Issuer("temporary", "Example Biotech", "US", primary_ticker=ticker)
        listing = Listing("temporary", ticker, exchange, "US", "USD", share_class,
                          "COMMON_EQUITY", True)
        evidence = SourceEvidence("SEC EDGAR", "https://www.sec.gov/example",
                                  "2026-12-04T00:00:00Z")
        return IssuerRecord(issuer, IssuerIdentifiers(country_code="US", cik="1234"),
                            listing, evidence)

    def test_import_persists_one_issuer_two_listings_and_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(Path(tmp) / "v35.sqlite")
            report = persist_issuer_records(store, [
                self.make_record("BIO", "XNAS", "Class A"),
                self.make_record("BIO.A", "XNYS", "Class A"),
            ])
            self.assertEqual(report.persisted_issuers, 1)
            self.assertEqual(report.persisted_listings, 2)
            self.assertGreaterEqual(report.persisted_evidence, 1)
            self.assertEqual(len(store.issuer_for_ticker("BIO")), 1)
            self.assertEqual(len(store.issuer_for_ticker("BIO.A")), 1)
            self.assertEqual(store.issuer_id_for_identifier("CIK", "1234"), "CIK:0000001234")
            store.close()

    def test_conflicting_duplicate_name_is_not_persisted_under_valid_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(Path(tmp) / "v35.sqlite")
            valid = self.make_record("BIO", "XNAS", "Class A")
            conflicting = IssuerRecord(
                Issuer("temporary", "Different Legal Company", "US", primary_ticker="FAKE"),
                IssuerIdentifiers(country_code="US", cik="1234"),
                Listing("temporary", "FAKE", "XNYS", "US", "USD", "Class A",
                        "COMMON_EQUITY", False),
                SourceEvidence("SEC EDGAR", "https://www.sec.gov/other",
                               "2026-12-04T00:00:00Z"),
            )
            report = persist_issuer_records(store, [valid, conflicting])
            self.assertEqual(len(report.rejected_records), 1)
            self.assertEqual(report.persisted_issuers, 1)
            self.assertEqual(report.persisted_listings, 1)
            self.assertEqual(store.issuer_for_ticker("FAKE"), [])
            store.close()

    def test_identical_evidence_is_counted_once_for_multiple_listings(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(Path(tmp) / "v35.sqlite")
            report = persist_issuer_records(store, [
                self.make_record("BIO", "XNAS", "Class A"),
                self.make_record("BIO.B", "XNYS", "Class A"),
            ])
            self.assertEqual(report.persisted_listings, 2)
            self.assertEqual(report.persisted_evidence, 1)
            store.close()

    def test_invalid_identity_is_reported_not_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(Path(tmp) / "v35.sqlite")
            record = self.make_record()
            bad = IssuerRecord(record.issuer, IssuerIdentifiers(country_code="US"),
                               record.listing, record.evidence)
            report = persist_issuer_records(store, [bad])
            self.assertEqual(report.persisted_issuers, 0)
            self.assertEqual(report.persisted_listings, 0)
            self.assertEqual(len(report.rejected_records), 1)
            store.close()


if __name__ == "__main__":
    unittest.main()
