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

    def test_evidence_confidence_uses_dimension_weights(self):
        signals = [
            self.sig("clinical_momentum", 80, c=0.1),
            self.sig("financial_resilience", 80, c=0.9),
        ]
        card = build_intelligence_card(
            "x", "X", "2026-01-01", signals, [],
            weights={"clinical_momentum": 0.1, "financial_resilience": 0.9},
            minimum_coverage=1.0,
            minimum_confidence=0.0,
        )
        self.assertAlmostEqual(card.evidence_confidence, 0.82)

    def test_low_weight_high_confidence_signal_cannot_mask_core_low_confidence(self):
        signals = [
            self.sig("clinical_momentum", 80, c=0.95),
            self.sig("financial_resilience", 80, c=0.2),
        ]
        card = build_intelligence_card(
            "x", "X", "2026-01-01", signals, [],
            weights={"clinical_momentum": 0.05, "financial_resilience": 0.95},
            minimum_coverage=1.0,
            minimum_confidence=0.6,
        )
        self.assertAlmostEqual(card.evidence_confidence, 0.2375)
        self.assertIsNone(card.opportunity_score)
        self.assertIn("INSUFFICIENT_EVIDENCE_CONFIDENCE", card.warnings)

    def test_unknown_not_zero(self):
        s=Signal("clinical_momentum",None,"UNKNOWN",EvidenceLevel.UNKNOWN,0,as_of="2026-01-01")
        card=build_intelligence_card("x","X","2026-01-01",[s],[])
        self.assertIsNone(card.opportunity_score)

    def test_risk_score_is_withheld_when_any_risk_dimension_is_unknown(self):
        unknown = Signal(
            "instrument_overhang", None, "UNKNOWN", EvidenceLevel.UNKNOWN, 0,
            as_of="2026-01-01",
        )
        card = build_intelligence_card(
            "x", "X", "2026-01-01", [],
            [self.sig("financing_risk", 35), unknown],
        )
        self.assertIsNone(card.risk_score)
        self.assertIn("RISK_DATA_INCOMPLETE", card.warnings)

    def test_risk_score_is_withheld_when_evidence_confidence_is_below_threshold(self):
        card = build_intelligence_card(
            "x", "X", "2026-01-01", [],
            [self.sig("financing_risk", 35, c=0.4)],
            minimum_confidence=0.6,
        )
        self.assertIsNone(card.risk_score)
        self.assertIn("RISK_DATA_INCOMPLETE", card.warnings)

    def test_risk_score_is_available_only_when_all_risk_dimensions_are_validated(self):
        card = build_intelligence_card(
            "x", "X", "2026-01-01", [],
            [self.sig("financing_risk", 30), self.sig("instrument_overhang", 50)],
        )
        self.assertEqual(card.risk_score, 40)
        self.assertNotIn("RISK_DATA_INCOMPLETE", card.warnings)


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
