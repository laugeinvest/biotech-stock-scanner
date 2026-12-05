from datetime import date
from decimal import Decimal
from v36.models import DilutionInstrument
from v36.dilution import summarize_instruments

def test_keyword_only_or_unknown_quantity_never_yields_fd_shares():
    item=DilutionInstrument("warrant",None,Decimal("2.50"),"USD",date(2028,1,1),"https://example.org/warrant",False)
    result=summarize_instruments([item],1000000)
    assert result.fully_diluted_shares is None
    assert result.status == "PARTIAL_RECONCILIATION"

def test_verified_complete_gross_ledger():
    item=DilutionInstrument("warrant",100000,Decimal("2.50"),"USD",date(2028,1,1),"https://example.org/warrant",True)
    result=summarize_instruments([item],1000000)
    assert result.fully_diluted_shares == 1100000
    assert result.status == "GROSS_SHARE_LEDGER_COMPLETE"
