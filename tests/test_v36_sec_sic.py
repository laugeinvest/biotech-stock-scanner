from v36.sec_sic import classify_sec_sic

def test_pharmaceutical_sic_is_biotech_candidate():
    result=classify_sec_sic("2836","Biological Products")
    assert result.biotech_candidate is True
    assert result.confidence=="CANDIDATE"

def test_research_sic_is_candidate_not_confirmed():
    result=classify_sec_sic(8731,"Commercial Physical and Biological Research")
    assert result.biotech_candidate is True
    assert "manual validation" in result.reason

def test_missing_sic_is_unknown():
    assert classify_sec_sic(None).confidence=="UNKNOWN"

def test_unlisted_sic_is_not_flagged_not_proven_negative():
    result=classify_sec_sic("7372")
    assert result.biotech_candidate is False
    assert "does not prove" in result.reason
