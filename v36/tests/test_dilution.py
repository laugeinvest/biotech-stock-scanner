import unittest
from datetime import date

from v36.dilution import DilutionInstrument, calculate_dilution


AS_OF = date(2026, 12, 4)


class DilutionTests(unittest.TestCase):
    def item(self, instrument_id, shares=100, **kwargs):
        return DilutionInstrument(
            instrument_id=instrument_id,
            instrument_type="WARRANT",
            source_url="https://www.sec.gov/Archives/example",
            shares_if_converted=shares,
            **kwargs,
        )

    def test_complete_known_warrants(self):
        result = calculate_dilution(1_000, [self.item("W-1", 200)], AS_OF)
        self.assertTrue(result.complete)
        self.assertEqual(result.known_incremental_shares, 200)
        self.assertEqual(result.fully_diluted_shares, 1_200)

    def test_unknown_conversion_terms_do_not_become_zero(self):
        result = calculate_dilution(1_000, [self.item("CONV-1", None)], AS_OF)
        self.assertFalse(result.complete)
        self.assertIsNone(result.fully_diluted_shares)
        self.assertEqual(result.known_incremental_shares, 0)
        self.assertEqual(result.unresolved_instruments, ("CONV-1",))

    def test_duplicate_instrument_is_not_double_counted(self):
        item = self.item("W-1", 200)
        result = calculate_dilution(1_000, [item, item], AS_OF)
        self.assertEqual(result.known_incremental_shares, 200)
        self.assertIsNone(result.fully_diluted_shares)
        self.assertEqual(result.duplicate_instrument_ids, ("W-1",))

    def test_expired_warrant_excluded(self):
        result = calculate_dilution(
            1_000,
            [self.item("OLD", 500, expiration_date=date(2026, 1, 1))],
            AS_OF,
        )
        self.assertTrue(result.complete)
        self.assertEqual(result.fully_diluted_shares, 1_000)
        self.assertEqual(result.excluded_expired_instruments, ("OLD",))

    def test_expiration_on_as_of_date_not_assumed_expired(self):
        result = calculate_dilution(
            1_000,
            [self.item("TODAY", 500, expiration_date=AS_OF)],
            AS_OF,
        )
        self.assertEqual(result.fully_diluted_shares, 1_500)

    def test_untrusted_or_missing_source_keeps_result_incomplete(self):
        item = DilutionInstrument("ATM-1", "ATM", "http://example.com", 0)
        result = calculate_dilution(1_000, [item], AS_OF)
        self.assertFalse(result.complete)
        self.assertIsNone(result.fully_diluted_shares)

    def test_negative_share_count_is_unresolved(self):
        result = calculate_dilution(1_000, [self.item("BAD", -10)], AS_OF)
        self.assertFalse(result.complete)
        self.assertIsNone(result.fully_diluted_shares)

    def test_cancelled_instrument_is_excluded(self):
        item = self.item("CANCELLED", 100, status="CANCELLED")
        result = calculate_dilution(1_000, [item], AS_OF)
        self.assertTrue(result.complete)
        self.assertEqual(result.fully_diluted_shares, 1_000)

    def test_generator_input_is_supported(self):
        result = calculate_dilution(1_000, (x for x in [self.item("W-1", 25)]), AS_OF)
        self.assertEqual(result.fully_diluted_shares, 1_025)

    def test_boolean_share_count_is_not_accepted_as_one_share(self):
        result = calculate_dilution(1_000, [self.item("BOOL", True)], AS_OF)
        self.assertFalse(result.complete)
        self.assertIsNone(result.fully_diluted_shares)

    def test_unknown_instrument_type_is_unresolved(self):
        item = DilutionInstrument("UNKNOWN", "MAGIC", "https://sec.gov/filing", 100)
        result = calculate_dilution(1_000, [item], AS_OF)
        self.assertFalse(result.complete)
        self.assertEqual(result.unresolved_instruments, ("UNKNOWN",))

    def test_https_url_without_hostname_is_unresolved(self):
        item = DilutionInstrument("BAD-URL", "WARRANT", "https://", 100)
        result = calculate_dilution(1_000, [item], AS_OF)
        self.assertFalse(result.complete)
        self.assertEqual(result.unresolved_instruments, ("BAD-URL",))

    def test_malformed_expiration_date_is_unresolved(self):
        item = DilutionInstrument("BAD-DATE", "WARRANT", "https://sec.gov/filing", 100, expiration_date="2027-01-01")
        result = calculate_dilution(1_000, [item], AS_OF)
        self.assertFalse(result.complete)
        self.assertEqual(result.unresolved_instruments, ("BAD-DATE",))

    def test_invalid_basic_shares_rejected(self):
        with self.assertRaises(ValueError):
            calculate_dilution(0, [], AS_OF)


if __name__ == "__main__":
    unittest.main()
