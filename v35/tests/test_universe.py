import unittest

from v35.core import Issuer, Listing, SourceEvidence
from v35.identity import IssuerIdentifiers
from v35.universe import IssuerRecord, normalize_issuer_records


def record(ticker="BIO", exchange="XNAS", share_class="Class A", cik="320193",
           name="Example Bio", url="https://www.sec.gov/Archives/example"):
    return IssuerRecord(
        issuer=Issuer("temporary", name, "US", primary_exchange=exchange,
                      primary_ticker=ticker),
        identifiers=IssuerIdentifiers(country_code="US", cik=cik),
        listing=Listing("temporary", ticker, exchange, "US", "USD", share_class,
                        "COMMON_EQUITY", True),
        evidence=SourceEvidence("SEC EDGAR", url, "2026-12-04T00:00:00Z"),
    )


class UniverseImportTests(unittest.TestCase):
    def test_same_issuer_multiple_listings_is_one_issuer(self):
        report = normalize_issuer_records([
            record("BIO", "XNAS", "Class A"),
            record("BIO", "XNYS", "ADR"),
        ])
        self.assertEqual(report.unique_issuer_count, 1)
        self.assertEqual(report.unique_listing_count, 2)
        self.assertEqual(report.accepted_records, 2)

    def test_duplicate_source_record_does_not_inflate_counts(self):
        report = normalize_issuer_records([record(), record()])
        self.assertEqual(report.unique_issuer_count, 1)
        self.assertEqual(report.unique_listing_count, 1)
        self.assertEqual(report.duplicate_issuer_records, 1)
        self.assertEqual(report.duplicate_listing_records, 1)

    def test_ticker_alone_is_not_accepted_as_issuer_identity(self):
        item = record(cik=None)
        item = IssuerRecord(item.issuer, IssuerIdentifiers(country_code="US"),
                            item.listing, item.evidence)
        report = normalize_issuer_records([item])
        self.assertEqual(report.accepted_records, 0)
        self.assertIn("no authoritative issuer identifier",
                      report.rejected_records[0]["reason"])

    def test_non_https_provenance_is_rejected(self):
        item = record(url="http://example.com/issuer")
        report = normalize_issuer_records([item])
        self.assertEqual(report.accepted_records, 0)
        self.assertIn("HTTPS", report.rejected_records[0]["reason"])

    def test_conflicting_legal_names_for_same_identity_are_rejected(self):
        report = normalize_issuer_records([
            record(name="Example Bio"),
            record(name="Different Legal Entity"),
        ])
        self.assertEqual(report.unique_issuer_count, 1)
        self.assertEqual(report.accepted_records, 1)
        self.assertIn("conflicting legal names",
                      report.rejected_records[0]["reason"])


if __name__ == "__main__":
    unittest.main()
