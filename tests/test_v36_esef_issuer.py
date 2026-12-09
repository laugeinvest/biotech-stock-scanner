from datetime import datetime,timezone
import pytest
from v36.esef_issuer import EsefIssuerLead,build_esef_issuer_batch,is_valid_lei

# Valid LEI used in public examples: Apple Inc.
LEI="HWUPKR0MPOU8FGXBT394"
NOW=datetime(2026,12,5,tzinfo=timezone.utc)

def lead(name="Example SE",country="DE",lei=LEI):
    return EsefIssuerLead(lei,name,"https://example.com/report",country)

def test_lei_validation_checks_shape_and_mod97():
    assert is_valid_lei(LEI)
    assert not is_valid_lei("HWUPKR0MPOU8FGXBT395")
    assert not is_valid_lei("short")

def test_esef_issuer_batch_uses_lei_as_stable_identity():
    batch=build_esef_issuer_batch((lead(),),NOW)
    assert batch.issuers[0].issuer_id=="lei:"+LEI
    assert batch.issuers[0].lei==LEI
    assert batch.issuers[0].domicile=="DE"

def test_conflicting_names_for_same_lei_are_quarantined():
    batch=build_esef_issuer_batch((lead("Example SE"),lead("Different SE")),NOW)
    assert batch.issuers==()
    assert any("quarantined" in warning for warning in batch.warnings)

def test_missing_country_remains_unknown_not_inferred():
    batch=build_esef_issuer_batch((lead(country=None),),NOW)
    assert batch.issuers[0].domicile=="ZZ"

def test_invalid_lei_and_non_https_report_rejected():
    with pytest.raises(ValueError):
        lead(lei="NOT-A-VALID-LEI")
    with pytest.raises(ValueError):
        EsefIssuerLead(LEI,"Example SE","http://example.com/report","DE")
