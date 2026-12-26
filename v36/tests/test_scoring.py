import unittest
from v36.models import Signal, EvidenceLevel, EvidenceRef
from v36.scoring import build_intelligence_card

class ScoringTests(unittest.TestCase):
    def sig(self,n,v,c=.9):
        evidence = EvidenceRef(
            source="Scoring unit-test fixture",
            url="https://www.sec.gov/Archives/edgar/data/1/fixture.htm",
            retrieved_at="2026-01-01T00:00:00+00:00",
        )
        return Signal(n,v,"POSITIVE",EvidenceLevel.VERIFIED,c,evidence=(evidence,),as_of="2026-01-01")

    def test_withholds_on_low_coverage(self):
        card=build_intelligence_card("LEI:X","ABC","2026-01-01",[self.sig("clinical_momentum",90)],[])
        self.assertIsNone(card.opportunity_score)
        self.assertIn("INSUFFICIENT_SIGNAL_COVERAGE",card.warnings)

    def test_scores_full_coverage(self):
        names=["clinical_momentum","financial_resilience","catalyst_quality","commercial_progress","ownership_quality","valuation_context"]
        card=build_intelligence_card("LEI:X","ABC","2026-01-01",[self.sig(n,80) for n in names],[])
        self.assertEqual(card.opportunity_score,80)
        self.assertEqual(card.data_coverage,1)

    def test_unknown_not_zero(self):
        s=Signal("clinical_momentum",None,"UNKNOWN",EvidenceLevel.UNKNOWN,0,as_of="2026-01-01")
        card=build_intelligence_card("x","X","2026-01-01",[s],[])
        self.assertIsNone(card.opportunity_score)


    def test_rejects_signal_from_different_reporting_date(self):
        with self.assertRaisesRegex(ValueError, "signal date must match"):
            build_intelligence_card("x", "X", "2026-01-02", [self.sig("clinical_momentum", 90)], [])

    def test_duplicate_signal_dimensions_are_rejected(self):
        with self.assertRaises(ValueError):
            build_intelligence_card("x","X","2026-01-01",[self.sig("clinical_momentum",80),self.sig("clinical_momentum",90)],[])

    def test_out_of_range_signal_is_rejected(self):
        with self.assertRaises(ValueError):
            build_intelligence_card("x","X","2026-01-01",[self.sig("clinical_momentum",101)],[])

    def test_nonfinite_weight_is_rejected(self):
        with self.assertRaises(ValueError):
            build_intelligence_card("x","X","2026-01-01",[],[],weights={"clinical_momentum":float("nan")})

    def test_negative_signal_is_inverted_for_opportunity_score(self):
        names=["clinical_momentum","financial_resilience","catalyst_quality","commercial_progress","ownership_quality","valuation_context"]
        signals=[Signal(n,20,"NEGATIVE",EvidenceLevel.VERIFIED,.9,evidence=(self.sig(n,20).evidence[0],),as_of="2026-01-01") for n in names]
        card=build_intelligence_card("x","X","2026-01-01",signals,[])
        self.assertEqual(card.opportunity_score,80)

    def test_unknown_direction_reduces_coverage(self):
        signals=[Signal("clinical_momentum",90,"UNKNOWN",EvidenceLevel.PARTIAL,.9,evidence=(self.sig("clinical_momentum",90).evidence[0],),as_of="2026-01-01")]
        card=build_intelligence_card("x","X","2026-01-01",signals,[])
        self.assertEqual(card.data_coverage,0)

if __name__=="__main__":
    unittest.main()
