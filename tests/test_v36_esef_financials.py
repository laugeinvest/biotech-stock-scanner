from datetime import datetime,timezone,date
from decimal import Decimal
from v36.esef_metrics import EsefMetricCandidate,EsefPeriod
from v36.esef_financials import to_financial_fact

def item(value=Decimal("100"),currency="iso4217:EUR",url="https://example.com/report"):
    return EsefMetricCandidate("cash","ifrs-full:CashAndCashEquivalents",value,currency,
        EsefPeriod("c",None,date(2025,12,31),True),url,
        datetime(2026,1,3,tzinfo=timezone.utc),"-3","review")

def test_europe_cash_candidate_converts_to_unverified_common_fact():
    fact,resolution=to_financial_fact((item(),),"cash")
    assert fact.value==Decimal("100")
    assert fact.currency=="EUR"
    assert fact.unit=="cash"
    assert fact.verified is False
    assert fact.period_end==date(2025,12,31)

def test_conflicting_europe_cash_candidates_do_not_create_financial_fact():
    fact,resolution=to_financial_fact((item(),item(Decimal("101"))),"cash")
    assert fact is None
    assert resolution.status=="AMBIGUOUS_VALUE"

def test_non_currency_europe_unit_does_not_create_financial_fact():
    fact,resolution=to_financial_fact((item(currency="shares"),),"cash")
    assert fact is None
    assert resolution.status=="INCOMPARABLE_UNIT"
