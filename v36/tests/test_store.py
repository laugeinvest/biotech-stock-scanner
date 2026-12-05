import tempfile,unittest
from datetime import date, datetime, timezone
from pathlib import Path
from v36.store import V36Store
from v36.learning import ForecastRecord,resolve_outcome
from v36.models import IntelligenceCard,Signal,EvidenceLevel
from v36.coverage import SourceCoverage

class StoreTests(unittest.TestCase):
    def test_forecast_outcome_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            s=V36Store(Path(d)/"v36.db")
            f=ForecastRecord("f","issuer","ABC",date(2026,1,1),30,"UP",.8,"v36",5.)
            s.save_forecast(f)
            s.save_outcome(resolve_outcome(f,date(2026,2,1),6))
            rows=s.evaluation_rows("v36")
            self.assertEqual(len(rows),1)
            self.assertAlmostEqual(rows[0]["total_return"],.2)
            s.close()

    def test_saving_same_card_twice_updates_without_foreign_key_failure(self):
        with tempfile.TemporaryDirectory() as d:
            s=V36Store(Path(d)/"v36.db")
            signal=Signal("clinical_momentum",80,"POSITIVE",EvidenceLevel.VERIFIED,.9,as_of="2026-01-01")
            card=IntelligenceCard("issuer","ABC","2026-01-01",80,None,.9,.7,(signal,),())
            s.save_card(card,"card-1")
            s.save_card(card,"card-1")
            count=s.db.execute("SELECT COUNT(*) FROM signals WHERE card_id='card-1'").fetchone()[0]
            self.assertEqual(count,1)
            s.close()

    def test_saving_forecast_again_preserves_existing_outcome(self):
        with tempfile.TemporaryDirectory() as d:
            s=V36Store(Path(d)/"v36.db")
            f=ForecastRecord("f","issuer","ABC",date(2026,1,1),30,"UP",.8,"v36",5.)
            s.save_forecast(f)
            s.save_outcome(resolve_outcome(f,date(2026,2,1),6))
            s.save_forecast(f)
            self.assertEqual(len(s.evaluation_rows("v36")),1)
            s.close()

    def test_source_coverage_roundtrip_and_market_filter(self):
        with tempfile.TemporaryDirectory() as d:
            s=V36Store(Path(d)/"v36.db")
            record=SourceCoverage("EDINET","JP","SUCCESS",datetime(2026,12,5,tzinfo=timezone.utc),100,80,20)
            s.save_coverage(record)
            rows=s.source_coverage_rows("JP")
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["accepted_issuers"],80)
            self.assertIsNone(rows[0]["expected_universe"])
            s.close()

    def test_issuer_profile_snapshot_roundtrip_is_deterministic(self):
        import json
        from v36.issuer_profile import build_issuer_profile
        from v36.biotech_candidates import BiotechCandidateAssessment
        from v36.models import EvidenceLevel, EvidenceRef
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"profiles.db")
            assessment=BiotechCandidateAssessment("issuer-1","REVIEW",("PIPELINE_DISCLOSURE",),0,1,
                ("https://issuer.example/pipeline",),"Review only")
            profile=build_issuer_profile("issuer-1","2026-12-05",assessment)
            first=store.save_issuer_profile(profile)
            second=store.save_issuer_profile(profile)
            self.assertEqual(first,second)
            rows=store.issuer_profile_rows("issuer-1")
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["payload"]["issuer_id"],"issuer-1")
            self.assertEqual(rows[0]["payload"]["biotech_assessment"]["status"],"REVIEW")
            store.close()

    def test_profile_serializer_rejects_unsupported_objects(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"profiles.db")
            with self.assertRaises(TypeError):
                store._json_value(object())
            store.close()

if __name__=="__main__":
    unittest.main()


    def test_latest_source_attempts_excludes_not_run_snapshots(self):
        from datetime import datetime,timezone
        from v36.coverage import SourceCoverage
        with tempfile.TemporaryDirectory() as d:
            s=V36Store(Path(d)/"v36.db")
            stamp=datetime(2026,12,5,tzinfo=timezone.utc)
            s.save_coverage(SourceCoverage("SEC EDGAR","US","SUCCESS",stamp,10,10,0))
            s.save_coverage(SourceCoverage("SEC EDGAR","US","NOT_RUN",stamp,0,0,0))
            latest=s.latest_source_attempts()
            self.assertEqual(latest["SEC EDGAR"]["state"],"SUCCESS")
            s.close()
