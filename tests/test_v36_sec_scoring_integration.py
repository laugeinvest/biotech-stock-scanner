from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from v36.adapters import AdapterBatch
from v36.issuers import Issuer, Listing
from v36.models import EvidenceLevel, EvidenceRef, Signal
from v36.scoring import build_intelligence_card
from v36.sec_submissions import SecFiling
from v36_sec_biotech_scan import run_scan


def _universe():
    issuer = Issuer(
        issuer_id="sec-cik-0000000001",
        legal_name="Example Therapeutics",
        domicile="US",
        listings=(Listing("EXM", "NASDAQ", "US", "USD", is_primary=True),),
    )
    return AdapterBatch(
        "SEC EDGAR company_tickers_exchange",
        "US",
        datetime(2026, 12, 22, tzinfo=timezone.utc),
        "https://www.sec.gov/files/company_tickers_exchange.json",
        (issuer,),
    )


class _Submissions:
    def fetch(self, cik):
        return SimpleNamespace(
            cik=cik,
            sic="2836",
            sic_description="Biological Products",
            source_url=f"https://data.sec.gov/submissions/CIK{cik}.json",
            recent_filings=(SecFiling(
                cik=cik,
                accession_number="0000000001-26-000001",
                form="10-Q",
                filing_date="2026-12-20",
                primary_document="quarterly.htm",
                primary_doc_url=(
                    "https://www.sec.gov/Archives/edgar/data/1/"
                    "000000000126000001/quarterly.htm"
                ),
            ),),
            skipped_primary_documents=0,
        )

    def fetch_primary_document(self, filing):
        assert isinstance(filing, SecFiling)
        return (b"<html><p>Our pipeline includes a Phase 1 drug candidate "
                b"for treatment of a rare disease.</p></html>")


class _Facts:
    def fetch(self, cik):
        return ()


class _Clinical:
    def search_issuer(self, issuer, **kwargs):
        return (), (), ()


def _signal(name, value, direction="POSITIVE", confidence=0.9):
    evidence = EvidenceRef(
        source="SEC filing fixture",
        url="https://www.sec.gov/Archives/edgar/data/1/fixture.htm",
        retrieved_at="2026-12-22T00:00:00+00:00",
    )
    return Signal(
        name=name,
        value=value,
        direction=direction,
        evidence_level=EvidenceLevel.VERIFIED,
        confidence=confidence,
        evidence=(evidence,),
        rationale="Fixture-backed, source-referenced signal",
        as_of="2026-12-22",
    )


def test_runner_builds_separate_scores_from_validated_source_referenced_signals(tmp_path):
    names = (
        "clinical_momentum",
        "financial_resilience",
        "catalyst_quality",
        "commercial_progress",
        "ownership_quality",
        "valuation_context",
    )
    signals = tuple(_signal(name, 70.0) for name in names)
    risk = (_signal("financing_risk", 35.0, direction="NEGATIVE"),)

    report, json_path, markdown_path = run_scan(
        _universe(),
        _Submissions(),
        _Facts(),
        _Clinical(),
        "2026-12-22",
        tmp_path,
        signals_by_issuer={"sec-cik-0000000001": signals},
        risk_signals_by_issuer={"sec-cik-0000000001": risk},
    )

    candidate = report["candidates"][0]
    assert candidate["opportunity_score"] == pytest.approx(70.0)
    assert candidate["risk_score"] == pytest.approx(35.0)
    assert candidate["evidence_confidence"] == pytest.approx(0.9)
    assert candidate["data_coverage"] == pytest.approx(1.0)
    assert candidate["score_status"] == "VALIDATED_INTELLIGENCE_CARD"
    assert report["status"] == "PARTIAL_ANALYSIS"  # FDA/instrument domains remain unavailable.
    assert json_path.is_file() and markdown_path.is_file()


def test_runner_rejects_scored_signal_without_source_evidence(tmp_path):
    signal = Signal(
        name="clinical_momentum",
        value=80.0,
        direction="POSITIVE",
        evidence_level=EvidenceLevel.VERIFIED,
        confidence=0.9,
        evidence=(),
        rationale="No source supplied",
        as_of="2026-12-22",
    )
    with pytest.raises(ValueError, match="HTTPS evidence reference"):
        run_scan(
            _universe(),
            _Submissions(),
            _Facts(),
            _Clinical(),
            "2026-12-22",
            tmp_path,
            signals_by_issuer={"sec-cik-0000000001": (signal,)},
        )


def test_runner_rejects_stale_scoring_evidence_date(tmp_path):
    signal = _signal("clinical_momentum", 80.0)
    signal = Signal(
        name=signal.name,
        value=signal.value,
        direction=signal.direction,
        evidence_level=signal.evidence_level,
        confidence=signal.confidence,
        evidence=signal.evidence,
        rationale=signal.rationale,
        as_of="2026-12-21",
    )
    with pytest.raises(ValueError, match="signal date"):
        run_scan(
            _universe(),
            _Submissions(),
            _Facts(),
            _Clinical(),
            "2026-12-22",
            tmp_path,
            signals_by_issuer={"sec-cik-0000000001": (signal,)},
        )


def test_scoring_engine_rejects_unreferenced_signal_even_when_called_directly():
    signal = Signal(
        name="clinical_momentum",
        value=80.0,
        direction="POSITIVE",
        evidence_level=EvidenceLevel.VERIFIED,
        confidence=0.9,
        evidence=(),
        rationale="No source supplied",
        as_of="2026-12-22",
    )
    with pytest.raises(ValueError, match="HTTPS evidence reference"):
        build_intelligence_card(
            "sec-cik-0000000001", "EXM", "2026-12-22", [signal], []
        )


def test_financing_filing_review_lead_does_not_create_a_risk_score(tmp_path):
    from v36.sec_submissions import SecFiling

    class _FinancingSubmissions(_Submissions):
        def fetch(self, cik):
            result = super().fetch(cik)
            fields = dict(result.__dict__)
            fields["recent_filings"] = (
                SecFiling(
                    cik=cik,
                    accession_number="0000000001-26-000000",
                    form="10-Q",
                    filing_date="2026-12-19",
                    primary_document="quarterly.htm",
                    primary_doc_url="https://www.sec.gov/Archives/edgar/data/1/000000000126000000/quarterly.htm",
                ),
                SecFiling(
                    cik=cik,
                    accession_number="0000000001-26-000001",
                    form="424B5",
                    filing_date="2026-12-20",
                    primary_document="prospectus.htm",
                    primary_doc_url="https://www.sec.gov/Archives/edgar/data/1/000000000126000001/prospectus.htm",
                ),
            )
            return SimpleNamespace(**fields)

    report, _, _ = run_scan(
        _universe(),
        _FinancingSubmissions(),
        _Facts(),
        _Clinical(),
        "2026-12-24",
        tmp_path,
    )

    candidate = report["candidates"][0]
    assert candidate["financing_review_leads"][0]["category"] == "PROSPECTUS_SUPPLEMENT"
    assert candidate["risk_score"] is None
    assert candidate["opportunity_score"] is None
    assert candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
    assert candidate["dilution"]["status"] == "NOT_ASSESSED_NO_DOCUMENTED_INSTRUMENT_RECONCILIATION"



def test_default_sec_fcf_signal_is_only_partial_and_does_not_create_scores(tmp_path):
    from decimal import Decimal
    from v36.sec_xbrl import SecXbrlFact

    periods = (
        ("2025-01-01", "2025-03-31"),
        ("2025-04-01", "2025-06-29"),
        ("2025-06-30", "2025-09-27"),
        ("2025-09-28", "2025-12-27"),
    )
    facts = []
    for index, (start, end) in enumerate(periods, 1):
        accession = f"0000000001-25-00000{index}"
        for concept, value in (
            ("NetCashProvidedByUsedInOperatingActivities", 100),
            ("PaymentsToAcquirePropertyPlantAndEquipment", 20),
        ):
            facts.append(SecXbrlFact(
                cik="0000000001",
                taxonomy="us-gaap",
                concept=concept,
                label=concept,
                value=Decimal(str(value)),
                unit="USD",
                start=start,
                end=end,
                form="10-Q",
                filed=end,
                accession_number=accession,
                frame=None,
                source_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json",
                retrieved_at=datetime(2025, 12, 31, tzinfo=timezone.utc),
            ))

    class _HistoricalSubmissions(_Submissions):
        def fetch(self, cik):
            return SimpleNamespace(
                cik=cik,
                sic="2836",
                sic_description="Biological Products",
                source_url=f"https://data.sec.gov/submissions/CIK{cik}.json",
                recent_filings=(SecFiling(
                    cik=cik,
                    accession_number="0000000001-25-000001",
                    form="10-Q",
                    filing_date="2025-12-20",
                    primary_document="quarterly.htm",
                    primary_doc_url="https://www.sec.gov/Archives/edgar/data/1/000000000125000001/quarterly.htm",
                ),),
                skipped_primary_documents=0,
            )

    class _PeriodFacts:
        def fetch(self, cik):
            assert cik == "0000000001"
            return tuple(facts)

    report, _, _ = run_scan(
        _universe(),
        _HistoricalSubmissions(),
        _PeriodFacts(),
        _Clinical(),
        "2025-12-31",
        tmp_path,
    )

    candidate = report["candidates"][0]
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
    assert candidate["evidence_confidence"] == pytest.approx(1.0)
    assert candidate["data_coverage"] == pytest.approx(0.25)
    assert candidate["score_status"] == "VALIDATED_SIGNAL_CARD_INCOMPLETE"
    assert report["status"] == "PARTIAL_ANALYSIS"
    assert report["status"] == "PARTIAL_ANALYSIS"


@pytest.mark.parametrize(
    "retrieved_at,published_at,error_match",
    [
        ("2026-12-23T00:00:00+00:00", None, "retrieved after"),
        ("2026-12-22T00:00:00+00:00", "2026-12-23", "published after"),
        ("not-a-date", None, "valid retrieved_at date"),
    ],
)
def test_scoring_rejects_future_or_invalid_evidence_provenance(
    retrieved_at, published_at, error_match
):
    from dataclasses import replace

    signal = _signal("clinical_momentum", 80.0)
    evidence = replace(
        signal.evidence[0],
        retrieved_at=retrieved_at,
        published_at=published_at,
    )
    signal = replace(signal, evidence=(evidence,))
    with pytest.raises(ValueError, match=error_match):
        build_intelligence_card(
            "sec-cik-0000000001", "EXM", "2026-12-22", [signal], []
        )


def test_scan_report_exposes_sec_filing_instrument_review_leads_without_reconciling_them(tmp_path):
    class _InstrumentSubmissions(_Submissions):
        def fetch_primary_document(self, filing):
            return (
                b"<html><p>Our pipeline includes a Phase 2 drug candidate for treatment. "
                b"We issued warrants to purchase up to 250,000 shares.</p></html>"
            )

    report, _, markdown_path = run_scan(
        _universe(),
        _InstrumentSubmissions(),
        _Facts(),
        _Clinical(),
        "2026-12-22",
        tmp_path,
    )
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "SEC instrument document review leads: 1" in markdown
    assert "WARRANT" in markdown
    assert "not reconciled as outstanding instruments" in markdown
    candidate = report["candidates"][0]
    leads = candidate["instrument_document_review_leads"]
    assert len(leads) == 1
    assert leads[0]["instrument_type"] == "WARRANT"
    assert leads[0]["status"] == "REVIEW_ONLY_NOT_RECONCILED"
    assert candidate["dilution"]["status"] == "NOT_ASSESSED_NO_DOCUMENTED_INSTRUMENT_RECONCILIATION"
    assert candidate["dilution"]["instruments"] == []
    assert "summary" not in candidate["dilution"]


@pytest.mark.parametrize("confidence", [float("nan"), -0.01, 1.01, True])
@pytest.mark.parametrize("signal_kind", ["opportunity", "risk"])
def test_scoring_rejects_non_finite_or_out_of_range_signal_confidence(confidence, signal_kind):
    from dataclasses import replace

    signal = _signal("clinical_momentum", 80.0)
    if signal_kind == "risk":
        signal = replace(signal, name="financing_risk", direction="NEGATIVE")
    # Deliberately bypass constructor validation to exercise the scoring
    # boundary independently (e.g. malformed deserialized objects).
    object.__setattr__(signal, "confidence", confidence)
    signals, risk_signals = ([], [signal]) if signal_kind == "risk" else ([signal], [])

    with pytest.raises(ValueError, match="signal confidence must be finite and in \\[0,1\\]"):
        build_intelligence_card(
            "sec-cik-0000000001", "EXM", "2026-12-22", signals, risk_signals
        )
