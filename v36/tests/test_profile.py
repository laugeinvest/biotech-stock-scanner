import unittest

from v36.classification import SectorSignal
from v36.profile import EvidenceItem, build_issuer_profile
from v36.trials import IssuerTrialProfile, TrialSponsorRecord


def signal(kind, source):
    return SectorSignal(kind, "Public registry", "https://example.org/source", source, "documented evidence")


def evidence(field, verified=True):
    return EvidenceItem(field, "Official filing", "https://example.org/filing", field + "-source", "field extracted", verified)


class IssuerProfileTests(unittest.TestCase):
    def setUp(self):
        self.issuer = IssuerTrialProfile("LEI:549300EXAMPLE00000001", "Example Therapeutics Inc.")

    def test_profile_combines_classification_and_trial_candidates(self):
        profile = build_issuer_profile(
            self.issuer,
            [signal("clinical_pipeline", "clinical-registry")],
            [TrialSponsorRecord("NCT01234567", "Trial", "Example Therapeutics", "https://clinicaltrials.gov/study/NCT01234567")],
            [evidence("identity"), evidence("sector"), evidence("clinical")],
        )
        self.assertEqual(profile.classification.category, "BIOTECH_CANDIDATE")
        self.assertEqual(len(profile.trial_candidates), 1)
        self.assertEqual(profile.trial_candidates[0].match_status, "NAME_MATCH_REVIEW")
        self.assertEqual(profile.research_readiness, "INCOMPLETE_REQUIRES_RESEARCH")
        self.assertIn("CLINICAL_SPONSOR_MATCH_REQUIRES_MANUAL_REVIEW", profile.warnings)

    def test_financial_and_dilution_gaps_block_research_ready(self):
        profile = build_issuer_profile(
            self.issuer,
            [signal("clinical_pipeline", "clinical-registry")],
            [],
            [evidence("identity"), evidence("sector"), evidence("clinical")],
        )
        self.assertLess(profile.coverage, 0.8)
        self.assertIn("FINANCIAL_EVIDENCE_MISSING", profile.warnings)
        self.assertIn("DILUTION_EVIDENCE_MISSING", profile.warnings)

    def test_research_ready_requires_broad_verified_coverage(self):
        profile = build_issuer_profile(
            self.issuer,
            [signal("clinical_pipeline", "clinical-registry")],
            [],
            [evidence(x) for x in ("identity", "sector", "clinical", "financial", "dilution")],
        )
        self.assertEqual(profile.coverage, 1.0)
        self.assertEqual(profile.evidence_confidence, 1.0)
        self.assertEqual(profile.research_readiness, "RESEARCH_READY")

    def test_invalid_evidence_is_not_counted(self):
        invalid = EvidenceItem("financial", "Unknown", "http://insecure", "source", "bad")
        profile = build_issuer_profile(
            self.issuer, [signal("clinical_pipeline", "clinical-registry")], [], [invalid]
        )
        self.assertEqual(profile.coverage, 0.0)
        self.assertIn("INVALID_EVIDENCE_RECORDS_REJECTED", profile.warnings)
        self.assertEqual(profile.research_readiness, "INCOMPLETE_REQUIRES_RESEARCH")

    def test_non_biotech_candidate_is_screening_only(self):
        profile = build_issuer_profile(self.issuer, [], [], [evidence("identity")])
        self.assertEqual(profile.research_readiness, "SCREENING_ONLY")


if __name__ == "__main__":
    unittest.main()
