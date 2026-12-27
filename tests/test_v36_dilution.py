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
    item=DilutionInstrument("warrant",100000,Decimal("2.50"),"USD",date(2028,1,1),"https://example.org/warrant",True,cashless_exercise=False)
    result=summarize_instruments([item],1000000)
    assert result.fully_diluted_shares == 1100000
    assert result.status == "GROSS_SHARE_LEDGER_COMPLETE"


def test_duplicate_instrument_ids_never_double_count():
    first=DilutionInstrument("warrant",100,Decimal("2.50"),"USD",date(2028,1,1),
        "https://example.org/a",True,instrument_id="W-1",cashless_exercise=False)
    duplicate=DilutionInstrument("warrant",100,Decimal("2.50"),"USD",date(2028,1,1),
        "https://example.org/b",True,instrument_id="W-1",cashless_exercise=False)
    result=summarize_instruments([first,duplicate],1000)
    assert result.fully_diluted_shares is None
    assert result.status=="DUPLICATE_INSTRUMENT_IDS"

def test_expired_warrant_is_excluded_when_as_of_date_is_supplied():
    expired=DilutionInstrument("warrant",100,Decimal("2.50"),"USD",date(2025,1,1),
        "https://example.org/expired",True,instrument_id="W-exp",cashless_exercise=False)
    active=DilutionInstrument("warrant",50,Decimal("3.00"),"USD",date(2028,1,1),
        "https://example.org/active",True,instrument_id="W-active",cashless_exercise=False)
    result=summarize_instruments([expired,active],1000,date(2026,1,1))
    assert result.excluded_expired_instruments==1
    assert result.known_underlying_shares==50
    assert result.fully_diluted_shares==1050

def test_cashless_exercise_does_not_claim_gross_quantity_as_net_dilution():
    item=DilutionInstrument("warrant",100,Decimal("2.50"),"USD",date(2028,1,1),
        "https://example.org/cashless",True,instrument_id="W-cashless",cashless_exercise=True)
    result=summarize_instruments([item],1000,date(2026,1,1))
    assert result.fully_diluted_shares is None
    assert any("Cashless exercise" in warning for warning in result.limitations)

def test_convertible_note_is_not_treated_as_one_for_one_warrant():
    item=DilutionInstrument("convertible_note",100000,Decimal("2.50"),"USD",date(2028,1,1),
        "https://example.org/convertible",True,instrument_id="C-1",cashless_exercise=False)
    result=summarize_instruments([item],1000,date(2026,1,1))
    assert result.fully_diluted_shares is None
    assert any("separate conversion logic" in warning for warning in result.limitations)

def test_registered_and_drawn_capacity_are_reported_separately():
    item=DilutionInstrument("warrant",100,Decimal("2.50"),"USD",date(2028,1,1),
        "https://example.org/warrant",True,instrument_id="W-2",cashless_exercise=False,
        registered_capacity=500,drawn_amount=100,capacity_unit="USD")
    result=summarize_instruments([item],1000,date(2026,1,1))
    assert result.registered_capacity==500
    assert result.drawn_capacity==100
    assert result.capacity_unit=="USD"

def test_capacity_cannot_exceed_registration():
    import pytest
    with pytest.raises(ValueError):
        DilutionInstrument("ATM",None,None,"USD",None,"https://example.org/atm",
            registered_capacity=100,drawn_amount=101)


def test_mixed_capacity_units_are_not_summed():
    a=DilutionInstrument("ATM",None,None,"USD",None,"https://example.org/a",
        registered_capacity=1000,drawn_amount=100,capacity_unit="USD")
    b=DilutionInstrument("equity_line",None,None,"USD",None,"https://example.org/b",
        registered_capacity=500,drawn_amount=50,capacity_unit="shares")
    result=summarize_instruments([a,b],1000)
    assert result.registered_capacity is None
    assert result.drawn_capacity is None
    assert result.capacity_unit is None
    assert any("units are missing or mixed" in item for item in result.limitations)


def test_instrument_rejects_strike_without_currency_and_fractional_quantity():
    import pytest
    with pytest.raises(ValueError):
        DilutionInstrument("warrant",100,Decimal("2.50"),None,date(2028,1,1),
            "https://example.org/warrant")
    with pytest.raises(ValueError):
        DilutionInstrument("warrant",100.5,Decimal("2.50"),"USD",date(2028,1,1),
            "https://example.org/warrant")

def test_instrument_rejects_negative_strike():
    import pytest
    with pytest.raises(ValueError):
        DilutionInstrument("warrant",100,Decimal("-1"),"USD",date(2028,1,1),
            "https://example.org/warrant")


def test_all_expired_instruments_are_not_reported_as_partial_active_dilution():
    expired = DilutionInstrument(
        "warrant", 100, Decimal("2.50"), "USD", date(2025, 1, 1),
        "https://example.org/expired", True,
        instrument_id="W-expired", cashless_exercise=False,
        registered_capacity=1000, drawn_amount=250, capacity_unit="USD",
    )
    result = summarize_instruments([expired], 1000, date(2026, 1, 1))
    assert result.status == "NO_ACTIVE_INSTRUMENTS"
    assert result.disclosed_instruments == 1
    assert result.excluded_expired_instruments == 1
    assert result.known_underlying_shares == 0
    assert result.fully_diluted_shares is None
    assert result.registered_capacity is None
    assert result.drawn_capacity is None
    assert any("All disclosed instruments expired" in item for item in result.limitations)


def test_unverified_instrument_capacity_is_not_aggregated():
    item = DilutionInstrument(
        "ATM", None, None, "USD", None, "https://example.org/unverified",
        False, registered_capacity=1000, drawn_amount=250, capacity_unit="USD",
    )
    result = summarize_instruments([item], 1000)
    assert result.registered_capacity is None
    assert result.drawn_capacity is None
    assert result.capacity_unit is None
    assert any("Unverified registered/drawn capacity excluded" in item for item in result.limitations)



def test_unverified_mixed_capacity_units_are_flagged_without_aggregation():
    usd = DilutionInstrument(
        "ATM", None, None, "USD", None, "https://example.org/unverified-usd",
        False, registered_capacity=1000, drawn_amount=250, capacity_unit="USD",
    )
    shares = DilutionInstrument(
        "equity_line", None, None, "USD", None, "https://example.org/unverified-shares",
        False, registered_capacity=500, drawn_amount=50, capacity_unit="shares",
    )
    result = summarize_instruments([usd, shares], 1000)
    assert result.registered_capacity is None
    assert result.drawn_capacity is None
    assert result.capacity_unit is None
    assert any("Unverified registered/drawn capacity excluded" in item for item in result.limitations)
    assert any("units are missing or mixed" in item for item in result.limitations)
