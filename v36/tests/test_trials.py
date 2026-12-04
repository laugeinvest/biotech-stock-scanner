import unittest

from v36.trials import (
    IssuerTrialProfile, TrialSponsorRecord, link_trial_sponsors, normalize_name,
)


def trial(sponsor, nct="NCT01234567", url=None):
    return TrialSponsorRecord(
        nct_id=nct,
        title="Example clinical study",
        sponsor_name=sponsor,
        source_url=url or "https://clinicaltrials.gov/study/" + nct,
    )


class TrialSponsorLinkTests(unittest.TestCase):
    def setUp(self):
        self.issuer = IssuerTrialProfile(
            issuer_id="LEI:549300EXAMPLE00000001",
            legal_name="Example Therapeutics, Inc.",
            verified_aliases=("Example Tx",),
        )

    def test_terminal_legal_suffix_is_normalized(self):
        self.assertEqual(normalize_name("Example Therapeutics, Inc."), "example therapeutics")

    def test_exact_legal_name_is_candidate_and_requires_review(self):
        result = link_trial_sponsors([self.issuer], [trial("EXAMPLE THERAPEUTICS")])[0]
        self.assertEqual(result.issuer_id, self.issuer.issuer_id)
        self.assertEqual(result.match_status, "NAME_MATCH_REVIEW")
        self.assertTrue(result.review_required)

    def test_explicit_alias_is_candidate_not_proof_of_ownership(self):
        result = link_trial_sponsors([self.issuer], [trial("Example Tx")])[0]
        self.assertEqual(result.match_status, "NAME_MATCH_REVIEW")
        self.assertTrue(result.review_required)

    def test_unregistered_subsidiary_name_is_not_fuzzy_matched(self):
        result = link_trial_sponsors(
            [self.issuer], [trial("Example Therapeutics Research Subsidiary")]
        )[0]
        self.assertEqual(result.match_status, "NO_MATCH")
        self.assertIsNone(result.issuer_id)

    def test_ambiguous_name_is_not_assigned(self):
        second = IssuerTrialProfile("CIK:0000000001", "Example Therapeutics LLC")
        result = link_trial_sponsors(
            [self.issuer, second], [trial("Example Therapeutics")]
        )[0]
        self.assertEqual(result.match_status, "AMBIGUOUS")
        self.assertIsNone(result.issuer_id)

    def test_missing_sponsor_is_unknown(self):
        result = link_trial_sponsors([self.issuer], [trial("")])[0]
        self.assertEqual(result.match_status, "UNKNOWN")

    def test_invalid_source_record_is_rejected(self):
        result = link_trial_sponsors(
            [self.issuer], [trial("Example Therapeutics", nct="BAD", url="http://bad")]
        )[0]
        self.assertEqual(result.match_status, "INVALID_SOURCE_RECORD")
        self.assertIsNone(result.issuer_id)

    def test_ticker_is_not_used_for_matching(self):
        result = link_trial_sponsors(
            [self.issuer], [trial("EXAMPLE") ]
        )[0]
        self.assertEqual(result.match_status, "NO_MATCH")


if __name__ == "__main__":
    unittest.main()
