import pytest

from v36.edinet import normalize_edinet_documents
from v36.dart import DartCorporationLead


def test_edinet_normalizer_executes_document_id_regex_and_rejects_bad_ids():
    payload = {
        "results": [
            {
                "docID": "S100TEST_01",
                "filerName": "Example Bio KK",
                "docTypeCode": "120",
                "edinetCode": "E12345",
            },
            {
                "docID": "../S100TEST",
                "filerName": "Unsafe Example",
                "docTypeCode": "120",
                "edinetCode": "E12346",
            },
        ]
    }
    leads = normalize_edinet_documents(payload)
    assert len(leads) == 1
    assert leads[0].document_id == "S100TEST_01"


@pytest.mark.parametrize(
    "source_url",
    [
        "https://opendart.fss.or.kr:444/api/company.json?corp_code=00123456",
        "https://opendart.fss.or.kr.evil.test/api/company.json?corp_code=00123456",
        "https://opendart.fss.or.kr/evil?corp_code=00123456",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456#fragment",
        "https://user:pass@opendart.fss.or.kr/api/company.json?corp_code=00123456",
    ],
)
def test_dart_source_url_rejects_noncanonical_authority_path_or_fragment(source_url):
    with pytest.raises(ValueError, match="official OpenDART HTTPS host"):
        DartCorporationLead(
            "00123456", "Example Bio", "123456", "20261201", source_url
        )


def test_dart_source_url_accepts_official_canonical_endpoint():
    lead = DartCorporationLead(
        "00123456",
        "Example Bio",
        "123456",
        "20261201",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456",
    )
    assert lead.source_url.startswith("https://opendart.fss.or.kr/api/company.json?")
