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
            record=SourceCoverage("EDINET","JP","PARTIAL",datetime(2026,12,5,tzinfo=timezone.utc),100,80,20)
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
            self.assertEqual(rows[0]["payload"]["biotech_assessment"]["triage_status"],"REVIEW")
            store.close()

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

    def test_identifier_observation_insert_count_is_idempotent(self):
        from v36.issuers import Issuer,Listing
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"identifiers.db")
            issuer=Issuer("issuer-1","Example Bio","US",lei="A"*20,
                listings=(Listing("EXB","NASDAQ","US","USD",isin="US0378331005",is_primary=True),))
            args=(issuer,"SEC EDGAR","https://www.sec.gov","2026-12-05T12:00:00+00:00")
            self.assertEqual(store.save_issuer_identifiers_from_snapshot(*args),2)
            self.assertEqual(store.save_issuer_identifiers_from_snapshot(*args),0)
            self.assertEqual(len(store.issuer_identifier_rows("issuer-1")),2)
            store.close()

    def test_fx_observations_roundtrip_preserves_multiple_sources_and_is_idempotent(self):
        from decimal import Decimal
        from v36.fx import FxRate
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"fx.db")
            first=FxRate("EUR","USD",Decimal("1.10"),date(2025,12,31),
                "ECB","https://www.ecb.europa.eu/rates",date(2026,1,2),False)
            second=FxRate("EUR","USD",Decimal("1.11"),date(2025,12,31),
                "Other official source","https://fx.example/rates",date(2026,1,2),False)
            first_id=store.save_fx_rate(first)
            self.assertEqual(store.save_fx_rate(first),first_id)
            store.save_fx_rate(second)
            rows=store.fx_rate_rows("EUR","USD","2025-12-31")
            self.assertEqual(len(rows),2)
            self.assertEqual({row["rate"] for row in rows},{"1.10","1.11"})
            self.assertEqual({row["verified"] for row in rows},{0})
            store.close()

    def test_fx_observations_rehydrate_as_typed_rates_for_conversion(self):
        from decimal import Decimal
        from v36.fx import FxRate, convert_financial_fact
        from v36.models import FinancialFact
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"fx-load.db")
            rate=FxRate("EUR","USD",Decimal("1.10"),date(2025,12,31),
                "ECB","https://www.ecb.europa.eu/rates",date(2026,1,2),True)
            store.save_fx_rate(rate)
            loaded=store.load_fx_rates("EUR","USD","2025-12-31")
            self.assertEqual(len(loaded),1)
            self.assertIsInstance(loaded[0],FxRate)
            self.assertEqual(loaded[0].rate,Decimal("1.10"))
            self.assertEqual(loaded[0].effective_date,date(2025,12,31))
            self.assertTrue(loaded[0].verified)
            fact=FinancialFact(Decimal("100"),"EUR",date(2025,12,31),
                "https://issuer.example/annual-report","Issuer filing",date(2026,1,2),verified=True)
            converted=convert_financial_fact(fact,loaded[0],"USD")
            self.assertEqual(converted.status,"CONVERTED_UNVERIFIED")
            self.assertEqual(converted.converted_value,Decimal("110.00"))
            store.close()

    def test_financial_fact_observations_roundtrip_preserves_provenance(self):
        from decimal import Decimal
        from v36.models import FinancialFact
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"facts.db")
            fact=FinancialFact(Decimal("1250000"),"EUR",date(2025,12,31),
                "https://issuer.example/annual-report","Issuer annual report",
                date(2026,1,15),unit="cash",verified=False)
            fact_id=store.save_financial_fact("issuer-42","cash_and_equivalents",fact)
            self.assertEqual(store.save_financial_fact("issuer-42","cash_and_equivalents",fact),fact_id)
            loaded=store.load_financial_facts("issuer-42","cash_and_equivalents")
            self.assertEqual(len(loaded),1)
            concept,restored=loaded[0]
            self.assertEqual(concept,"cash_and_equivalents")
            self.assertEqual(restored.value,Decimal("1250000"))
            self.assertEqual(restored.currency,"EUR")
            self.assertEqual(restored.period_end,date(2025,12,31))
            self.assertEqual(restored.source_url,fact.source_url)
            self.assertFalse(restored.verified)
            self.assertEqual(store.issuer_financial_facts("issuer-42"),(restored,))
            store.close()


    def test_financial_fact_ledger_retains_conflicting_sources_and_filters(self):
        from decimal import Decimal
        from v36.models import FinancialFact
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"facts-conflicts.db")
            period=date(2025,12,31)
            retrieved=date(2026,1,15)
            first=FinancialFact(Decimal("1250000"),"EUR",period,
                "https://issuer.example/annual-report","Issuer annual report",retrieved,
                unit="cash",verified=False)
            second=FinancialFact(Decimal("1240000"),"EUR",period,
                "https://regulator.example/filing","Regulator filing",retrieved,
                unit="cash",verified=True)
            other_concept=FinancialFact(Decimal("300000"),"EUR",period,
                "https://issuer.example/debt","Issuer annual report",retrieved,
                unit="currency",verified=False)
            other_issuer=FinancialFact(Decimal("900000"),"USD",period,
                "https://other.example/report","Other issuer report",retrieved,
                unit="cash",verified=False)

            store.save_financial_fact("issuer-42","cash_and_equivalents",first)
            store.save_financial_fact("issuer-42","cash_and_equivalents",second)
            store.save_financial_fact("issuer-42","total_debt",other_concept)
            store.save_financial_fact("issuer-99","cash_and_equivalents",other_issuer)

            all_facts=store.load_financial_facts("issuer-42")
            cash_facts=store.load_financial_facts("issuer-42","cash_and_equivalents")
            self.assertEqual(len(all_facts),3)
            self.assertEqual(len(cash_facts),2)
            self.assertEqual(
                {(fact.value,fact.source_name,fact.verified) for _,fact in cash_facts},
                {
                    (Decimal("1250000"),"Issuer annual report",False),
                    (Decimal("1240000"),"Regulator filing",True),
                },
            )
            self.assertEqual(len(store.issuer_financial_facts("issuer-99")),1)
            store.close()


    def test_clinical_enrichment_snapshot_roundtrip_is_deterministic(self):
        from v36.clinical_enrichment import (
            ClinicalIssuerCoverage, ClinicalTrialsEnrichment,
        )
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"clinical.db")
            enrichment=ClinicalTrialsEnrichment(
                studies=(),
                sponsor_matches=(),
                coverage=(ClinicalIssuerCoverage(
                    "issuer-1","SUCCESS",0,0,()),),
                conflicted_study_ids=(),
                errors=(),
            )
            first=store.save_clinical_enrichment(enrichment,"2026-12-05")
            second=store.save_clinical_enrichment(enrichment,"2026-12-05")
            self.assertEqual(first,second)
            rows=store.clinical_enrichment_rows("2026-12-05")
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["run_id"],first)
            self.assertEqual(rows[0]["payload"]["coverage"][0]["issuer_id"],"issuer-1")
            store.close()

    def test_clinical_enrichment_snapshot_rejects_invalid_date(self):
        from v36.clinical_enrichment import ClinicalTrialsEnrichment
        with tempfile.TemporaryDirectory() as d:
            store=V36Store(Path(d)/"clinical-invalid.db")
            with self.assertRaises(ValueError):
                store.save_clinical_enrichment(
                    ClinicalTrialsEnrichment((),(),(),(),()),"not-a-date")
            store.close()

if __name__ == "__main__":
    unittest.main()
