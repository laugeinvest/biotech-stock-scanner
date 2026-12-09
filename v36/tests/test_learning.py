import unittest
from datetime import date
from v36.learning import ForecastRecord, resolve_outcome, brier_score, directional_accuracy, max_drawdown

class LearningTests(unittest.TestCase):
    def f(self):
        return ForecastRecord("f1","issuer","ABC",date(2026,1,1),30,"UP",.7,"v36.0.0",10.)

    def test_no_lookahead(self):
        with self.assertRaises(ValueError):
            resolve_outcome(self.f(),date(2026,1,20),12)

    def test_resolve_after_horizon(self):
        r=resolve_outcome(self.f(),date(2026,2,1),12)
        self.assertAlmostEqual(r.total_return,.2)
        self.assertTrue(r.outcome_up)

    def test_brier(self):
        self.assertAlmostEqual(brier_score([.8,.2],[True,False]),.04)

    def test_direction_accuracy(self):
        self.assertEqual(directional_accuracy(["UP","DOWN","NEUTRAL"],[True,True,False]),.5)

    def test_drawdown(self):
        self.assertAlmostEqual(max_drawdown([.1,-.2,.1]),.2)

    def test_brier_rejects_mismatched_input_lengths(self):
        with self.assertRaises(ValueError):
            brier_score([.5,.7],[True])

    def test_direction_accuracy_rejects_mismatched_input_lengths(self):
        with self.assertRaises(ValueError):
            directional_accuracy(["UP","DOWN"],[True])

    def test_brier_rejects_nonfinite_probability(self):
        with self.assertRaises(ValueError):
            brier_score([float("nan")],[True])

    def test_forecast_rejects_nonfinite_probability(self):
        with self.assertRaises(ValueError):
            ForecastRecord("f","issuer","ABC",date(2026,1,1),30,"UP",float("nan"),"v36",10.)

    def test_drawdown_rejects_returns_below_total_loss(self):
        with self.assertRaises(ValueError):
            max_drawdown([-.2,-1.1])

if __name__=="__main__":
    unittest.main()
