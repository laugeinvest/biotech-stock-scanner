import tempfile, unittest
from pathlib import Path
from v35.core import Issuer, Listing, SourceEvidence, FinancialFact, EvidenceStatus
from v35.store import EvidenceStore
from v35.identity import IssuerIdentifiers

class EvidenceStoreTest(unittest.TestCase):
    def test_round_trip_issuer_listing_and_fact(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(Path(tmp) / "test.sqlite")
            issuer = Issuer("LEI:ABC", "Example Therapeutics", "US", lei="ABC")
            store.upsert_issuer(issuer)
            store.upsert_listing(Listing("LEI:ABC", "EXMP", "XNAS", "US", "USD", "Class A", is_primary=True))
            evidence = SourceEvidence("SEC", "https://www.sec.gov/example", "2026-12-04T00:00:00Z")
            store.add_evidence("ev1", evidence)
            fact = FinancialFact("LEI:ABC", "cash", 12.5, "USD", "USD", "2026-01-01", "2026-09-30",
                                 "2026-11-01", EvidenceStatus.VERIFIED, evidence, "XBRL")
            store.add_financial_fact("fact1", fact, "ev1")
            self.assertEqual(len(store.issuer_for_ticker("EXMP")), 1)
            self.assertEqual(store.facts("LEI:ABC", "cash")[0]["value"], 12.5)
            store.close()

if __name__ == "__main__": unittest.main()
