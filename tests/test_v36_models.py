import pytest
from datetime import date
from decimal import Decimal
from v36.models import FinancialFact, DilutionInstrument

def test_financial_fact_requires_provenance():
    with pytest.raises(ValueError):
        FinancialFact(Decimal("10"),"USD",date(2026,3,31),"","",date(2026,4,1))

def test_negative_warrant_quantity_rejected():
    with pytest.raises(ValueError):
        DilutionInstrument("warrant",-1,Decimal("1"),"USD",None,"https://example.org/warrant")
