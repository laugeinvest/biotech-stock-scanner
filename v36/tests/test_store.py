import tempfile,unittest
from datetime import date
from pathlib import Path
from v36.store import V36Store
from v36.learning import ForecastRecord,resolve_outcome
class StoreTests(unittest.TestCase):
 def test_forecast_outcome_roundtrip(self):
  with tempfile.TemporaryDirectory() as d:
   s=V36Store(Path(d)/"v36.db"); f=ForecastRecord("f","issuer","ABC",date(2026,1,1),30,"UP",.8,"v36",5.); s.save_forecast(f); s.save_outcome(resolve_outcome(f,date(2026,2,1),6)); rows=s.evaluation_rows("v36"); self.assertEqual(len(rows),1); self.assertAlmostEqual(rows[0]["total_return"],.2); s.close()
if __name__=="__main__": unittest.main()
