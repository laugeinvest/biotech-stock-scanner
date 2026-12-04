import unittest
from v36.models import Signal,EvidenceLevel
from v36.scoring import build_intelligence_card
class ScoringTests(unittest.TestCase):
 def sig(self,n,v,c=.9): return Signal(n,v,"POSITIVE",EvidenceLevel.VERIFIED,c,as_of="2026-01-01")
 def test_withholds_on_low_coverage(self):
  card=build_intelligence_card("LEI:X","ABC","2026-01-01",[self.sig("clinical_momentum",90)],[]); self.assertIsNone(card.opportunity_score); self.assertIn("INSUFFICIENT_SIGNAL_COVERAGE",card.warnings)
 def test_scores_full_coverage(self):
  names=["clinical_momentum","financial_resilience","catalyst_quality","commercial_progress","ownership_quality","valuation_context"]; card=build_intelligence_card("LEI:X","ABC","2026-01-01",[self.sig(n,80) for n in names],[]); self.assertEqual(card.opportunity_score,80); self.assertEqual(card.data_coverage,1)
 def test_unknown_not_zero(self):
  s=Signal("clinical_momentum",None,"UNKNOWN",EvidenceLevel.UNKNOWN,0,as_of="2026-01-01"); card=build_intelligence_card("x","X","2026-01-01",[s],[]); self.assertIsNone(card.opportunity_score)
if __name__=="__main__": unittest.main()
