import pytest

from v36.edinet import normalize_edinet_documents
from v36.dart import DartCorporationLead, normalize_dart_corporations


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


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pass@api.edinet-fsa.go.jp/api/v2/documents.json",
        "https://api.edinet-fsa.go.jp:444/api/v2/documents.json",
        "https://api.edinet-fsa.go.jp.evil.test/api/v2/documents.json",
        "https://api.edinet-fsa.go.jp/api/v2/other",
        "https://api.edinet-fsa.go.jp/api/v2/documents.json#fragment",
    ],
)
def test_edinet_transport_rejects_noncanonical_official_urls(url):
    from v36.edinet import EdinetClient

    client = EdinetClient("runtime-secret", opener=lambda *args, **kwargs: None)
    with pytest.raises(ValueError, match="canonical official HTTPS"):
        client._get(url, {})


def test_dart_client_rejects_xml_entity_declarations_in_corporation_archive():
    from io import BytesIO
    from zipfile import ZipFile
    from v36.dart import DartClient

    output = BytesIO()
    xml = b'<!DOCTYPE result [<!ENTITY x "expanded">]><result><list><corp_code>00123456</corp_code><corp_name>&x;</corp_name></list></result>'
    with ZipFile(output, "w") as archive:
        archive.writestr("CORPCODE.xml", xml)

    class Response:
        def read(self, size=-1):
            return output.getvalue()

        def close(self):
            pass

    client = DartClient("runtime-secret", opener=lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="DTD or entity"):
        client.fetch_corporations()


def test_dart_filing_pagination_fails_instead_of_silently_truncating_without_total_pages():
    import json
    from v36.dart import DartClient

    payload = {
        "status": "000",
        "list": [{
            "rcept_no": "20261205000001",
            "report_nm": "Annual Report",
            "rcept_dt": "20261205",
        }],
    }

    class Response:
        def read(self, size=-1):
            return json.dumps(payload).encode()

        def close(self):
            pass

    client = DartClient("secret", opener=lambda *args, **kwargs: Response())
    with pytest.raises(RuntimeError, match="repeated a page without new receipt records"):
        client.list_filings(
            "00123456", "2026-01-01", "2026-12-05", page_size=1, max_pages=2
        )


def test_dart_filing_pagination_rejects_empty_page_before_declared_final_page():
    import json
    from v36.dart import DartClient

    payloads = [
        {
            "status": "000",
            "total_page": 2,
            "list": [{
                "rcept_no": "20261205000001",
                "report_nm": "Annual Report",
                "rcept_dt": "20261205",
            }],
        },
        {"status": "000", "total_page": 2, "list": []},
    ]

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def read(self, size=-1):
            return json.dumps(self.payload).encode()

        def close(self):
            pass

    def opener(request, timeout):
        page = int(request.full_url.split("page_no=")[1].split("&")[0])
        return Response(payloads[page - 1])

    client = DartClient("secret", opener=opener)
    with pytest.raises(RuntimeError, match="empty page"):
        client.list_filings(
            "00123456", "2026-01-01", "2026-12-05", page_size=1, max_pages=2
        )


def test_dart_filing_pagination_rejects_repeated_full_page():
    import json
    from v36.dart import DartClient

    payload = {
        "status": "000",
        "total_page": 2,
        "list": [{
            "rcept_no": "20261205000001",
            "report_nm": "Annual Report",
            "rcept_dt": "20261205",
        }],
    }

    class Response:
        def read(self, size=-1):
            return json.dumps(payload).encode()

        def close(self):
            pass

    client = DartClient("secret", opener=lambda *args, **kwargs: Response())
    with pytest.raises(RuntimeError, match="repeated a page"):
        client.list_filings(
            "00123456", "2026-01-01", "2026-12-05", page_size=1, max_pages=2
        )


@pytest.mark.parametrize(
    "source_url",
    [
        "https://opendart.fss.or.kr/api/company.json?corp_code=87654321",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456&extra=1",
        "https://opendart.fss.or.kr/api/company.json?corp_code",
    ],
)
def test_dart_source_url_must_match_exact_corporation_identity(source_url):
    with pytest.raises(ValueError, match="match its corp_code"):
        DartCorporationLead(
            "00123456", "Example Bio", "123456", "20261201", source_url
        )


@pytest.mark.parametrize(
    "document_id",
    [
        "", None, 123, "../S100TEST", "./S100TEST", "S100/TEST", "S100//TEST",
        "S100\\\\TEST", "S100?x=1", "S100#fragment", "S100%2fTEST",
        "S100 TEST", " S100TEST", "S100TEST ", "S100:TEST", "S100;TEST",
        "S100&TEST", "S100=TEST", "S100+TEST", "S100\nTEST",
        "S100\rTEST", "Ｓ１００ＴＥＳＴ", "<S100TEST>", "S100.TEST",
        "S100@TEST", "S100|TEST",
    ],
)
def test_edinet_document_id_rejects_all_non_token_forms(document_id):
    payload = {
        "results": [{
            "docID": document_id,
            "filerName": "Example Bio KK",
            "docTypeCode": "120",
        }]
    }
    assert normalize_edinet_documents(payload) == ()


@pytest.mark.parametrize(
    "source_url",
    [
        "https://opendart.fss.or.kr./api/company.json?corp_code=00123456",
        "https://OPENDART.FSS.OR.KR/api/company.json?corp_code=00123456",
        "https://opendart.fss.or.kr:80/api/company.json?corp_code=00123456",
        "https://opendart.fss.or.kr:444/api/company.json?corp_code=00123456",
        "ftp://opendart.fss.or.kr/api/company.json?corp_code=00123456",
        "//opendart.fss.or.kr/api/company.json?corp_code=00123456",
        "https://opendart.fss.or.kr/api/company.json/extra?corp_code=00123456",
        "https://opendart.fss.or.kr/api/../api/company.json?corp_code=00123456",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456&corp_code=00123456",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456#x",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456%26x",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456&x=1",
        "https://opendart.fss.or.kr/api/company.json?corp_code=%30%30%31%32%33%34%35%36",
        "https://opendart.fss.or.kr/api/company.json?corp_code=00123456\\n",
        "https://opendart.fss.or.kr/api/company.json?corp_code=",
        "https://opendart.fss.or.kr/api/company.json?corp_code=0012345",
        "https://opendart.fss.or.kr/api/company.json?corp_code=001234567",
    ],
)
def test_dart_provenance_url_rejects_noncanonical_variants(source_url):
    with pytest.raises(ValueError):
        DartCorporationLead(
            "00123456", "Example Bio", "123456", "20261201", source_url
        )


@pytest.mark.parametrize("document_id", ["S100TEST", "S100_TEST", "S100-TEST", "a1B2c3"])
def test_edinet_document_id_accepts_safe_ascii_tokens(document_id):
    payload = {
        "results": [{
            "docID": document_id,
            "filerName": "Example Bio KK",
            "docTypeCode": "120",
        }]
    }
    leads = normalize_edinet_documents(payload)
    assert len(leads) == 1
    assert leads[0].document_id == document_id


def test_dart_client_rejects_utf16_encoded_xml_entity_declarations():
    from io import BytesIO
    from zipfile import ZipFile
    from v36.dart import DartClient

    xml = '<!DOCTYPE result [<!ENTITY x "expanded">]><result><list/></result>'.encode("utf-16")
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("CORPCODE.xml", xml)

    class Response:
        def read(self, size=-1):
            return output.getvalue()

        def close(self):
            pass

    client = DartClient("runtime-secret", opener=lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="DTD or entity"):
        client.fetch_corporations()


def test_edinet_document_id_rejects_100_separator_position_mutations():
    separators = [
        "/", "\\\\", ".", "?", "#", ":", ";", "&", "=", "+",
        " ", "\\t", "\\n", "%", "@", "|", "!", "$", "^", "~",
    ]
    accepted = []
    for separator in separators:
        for position in range(1, 6):
            mutated = "S100TEST"
            mutated = mutated[:position] + separator + mutated[position:]
            payload = {
                "results": [{
                    "docID": mutated,
                    "filerName": "Example Bio KK",
                    "docTypeCode": "120",
                }]
            }
            if normalize_edinet_documents(payload):
                accepted.append(mutated)
    assert accepted == []


@pytest.mark.parametrize("modify_date", ["20261301", "20260230", "00000000"])
def test_dart_lead_rejects_impossible_calendar_modification_dates(modify_date):
    with pytest.raises(ValueError, match="real calendar date"):
        DartCorporationLead(
            "00123456",
            "Example Bio",
            "123456",
            modify_date,
            "https://opendart.fss.or.kr/api/company.json?corp_code=00123456",
        )


@pytest.mark.parametrize("modify_date", ["20261301", "20260230", "00000000"])
def test_dart_normalizer_does_not_promote_impossible_modification_dates(modify_date):
    leads = normalize_dart_corporations({
        "list": [{
            "corp_code": "00123456",
            "corp_name": "Example Bio",
            "stock_code": "123456",
            "modify_date": modify_date,
        }]
    })
    assert len(leads) == 1
    assert leads[0].modify_date is None
