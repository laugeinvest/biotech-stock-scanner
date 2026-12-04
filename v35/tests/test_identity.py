import unittest

from v35.identity import IdentityError, IssuerIdentifiers, canonical_issuer_key, same_issuer


class IssuerIdentityTest(unittest.TestCase):
    def test_same_lei_unifies_adr_and_home_listing_records(self):
        home = IssuerIdentifiers(country_code="US", lei="5493001KJTIIGC8Y1R12")
        adr = IssuerIdentifiers(country_code="US", lei="5493001KJTIIGC8Y1R12")
        self.assertEqual(canonical_issuer_key(home), canonical_issuer_key(adr))
        self.assertTrue(same_issuer(home, adr))

    def test_cik_is_normalized_and_source_qualified(self):
        self.assertEqual(
            canonical_issuer_key(IssuerIdentifiers(country_code="US", cik="320193")),
            "CIK:0000320193",
        )

    def test_same_ticker_is_not_an_identity_key(self):
        left = IssuerIdentifiers(country_code="US")
        right = IssuerIdentifiers(country_code="CA")
        self.assertFalse(same_issuer(left, right))

    def test_market_specific_ids_cannot_cross_countries(self):
        with self.assertRaises(IdentityError):
            canonical_issuer_key(IssuerIdentifiers(country_code="US", edinet_code="E12345"))

    def test_japan_corporate_number_validation(self):
        self.assertEqual(
            canonical_issuer_key(IssuerIdentifiers(country_code="JP", japan_corporate_number="1234567890123")),
            "JP_CORP:1234567890123",
        )
        with self.assertRaises(IdentityError):
            canonical_issuer_key(IssuerIdentifiers(country_code="JP", japan_corporate_number="123"))

    def test_no_identifier_never_falls_back_to_ticker_or_name(self):
        with self.assertRaises(IdentityError):
            canonical_issuer_key(IssuerIdentifiers(country_code="GB"))


if __name__ == "__main__":
    unittest.main()
