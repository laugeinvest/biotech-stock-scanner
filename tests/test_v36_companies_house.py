import base64
import json
from email.message import Message
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from v36.companies_house import CompaniesHouseClient, _RejectRedirects



def test_search_does_not_trust_boolean_total_results_as_pagination_metadata():
    pages = [
        {"items": [{"company_number": "A1", "title": "Alpha Bio Ltd"}], "total_results": True},
        {"items": [{"company_number": "B2", "title": "Beta Bio Ltd"}], "total_results": 2},
    ]
    calls = []

    def opener(request, timeout):
        from urllib.parse import parse_qs, urlparse
        start = int(parse_qs(urlparse(request.full_url).query)["start_index"][0])
        calls.append(start)
        return Response(json.dumps(pages[len(calls) - 1]).encode())

    client = CompaniesHouseClient(
        "fixture-key", opener=opener, page_size=1, max_pages=3, retry_attempts=0
    )
    candidates = client.search_companies("biotech")

    assert calls == [0, 1]
    assert [candidate.company_number for candidate in candidates] == ["A1", "B2"]


def payload(items, total=1):
    return json.dumps({"items": items, "total_results": total}).encode()


class Response:
    def __init__(self, body):
        self.body = body
        self.closed = False
    def read(self, size=-1):
        return self.body[:size]
    def close(self):
        self.closed = True


def item(number="SC123456", title="Example Therapeutics Ltd"):
    return {"company_number": number, "title": title,
            "company_status": "active", "company_type": "ltd"}


def test_search_uses_basic_runtime_auth_and_preserves_identity_provenance():
    seen = []
    response = Response(payload([item()]))
    def opener(request, timeout):
        seen.append((request, timeout))
        return response
    client = CompaniesHouseClient("runtime-key", opener=opener)
    results = client.search_companies("Example Therapeutics")
    assert len(results) == 1
    assert results[0].company_number == "SC123456"
    assert results[0].company_profile_url.endswith("/company/SC123456")
    assert results[0].source_url.startswith("https://api.company-information.service.gov.uk/search/companies?")
    assert results[0].retrieved_at.tzinfo is not None
    assert seen[0][0].get_method() == "GET"
    assert seen[0][0].get_header("Authorization") == "Basic " + base64.b64encode(b"runtime-key:").decode()
    assert seen[0][1] == 15.0
    assert response.closed


def test_search_pagination_is_bounded_and_deduplicates_company_number():
    calls = []
    def opener(request, timeout):
        calls.append(request.full_url)
        if len(calls) == 1:
            return Response(payload([item()], total=250))
        return Response(payload([item(), item("SC654321", "Second Bio Ltd")], total=250))
    client = CompaniesHouseClient("key", opener=opener, max_pages=2, page_size=100)
    results = client.search_companies("bio")
    assert len(calls) == 2
    assert "start_index=100" in calls[1]
    assert [x.company_number for x in results] == ["SC123456", "SC654321"]


def test_search_rejects_empty_query_and_invalid_runtime_config():
    client = CompaniesHouseClient("key", opener=lambda *a, **k: Response(b'{"items": []}'))
    with pytest.raises(ValueError, match="query"):
        client.search_companies(" ")
    for kwargs in ({"max_pages": 11}, {"page_size": 101}, {"timeout": float("inf")},
                   {"retry_attempts": 4}, {"max_response_bytes": True}):
        with pytest.raises((TypeError, ValueError)):
            CompaniesHouseClient("key", opener=lambda *a, **k: None, **kwargs)


def test_response_size_limit_is_enforced():
    client = CompaniesHouseClient("key", opener=lambda *a, **k: Response(b"x" * 20),
                                  max_response_bytes=10, retry_attempts=0)
    with pytest.raises(ValueError, match="size limit"):
        client.search_companies("bio")


def test_only_transient_http_errors_are_retried_with_bounded_retry_after():
    headers = Message()
    headers["Retry-After"] = "99"
    calls, sleeps = [], []
    def opener(request, timeout):
        calls.append(request.full_url)
        if len(calls) == 1:
            raise HTTPError(request.full_url, 429, "slow down", headers, None)
        return Response(payload([item()]))
    client = CompaniesHouseClient("key", opener=opener, sleep=sleeps.append,
                                  retry_max_seconds=2, retry_attempts=1)
    assert len(client.search_companies("bio")) == 1
    assert len(calls) == 2
    assert sleeps == [2.0]


def test_permanent_http_error_is_not_retried():
    calls = []
    def opener(request, timeout):
        calls.append(request.full_url)
        raise HTTPError(request.full_url, 403, "forbidden", Message(), None)
    client = CompaniesHouseClient("key", opener=opener, sleep=lambda _: pytest.fail("must not sleep"))
    with pytest.raises(HTTPError) as error:
        client.search_companies("bio")
    assert error.value.code == 403
    assert len(calls) == 1


def test_candidate_identity_is_trimmed_before_deduplication_and_url_encoding():
    client = CompaniesHouseClient("key", opener=lambda *a, **k: Response(payload([
        item(" SC123456 ", " Example Therapeutics Ltd "),
        item("SC123456", "Example Therapeutics Ltd"),
        item("SC/654321", "Second Bio Ltd"),
    ], total=3)))
    results = client.search_companies("bio")
    assert [candidate.company_number for candidate in results] == ["SC123456", "SC/654321"]
    assert results[0].title == "Example Therapeutics Ltd"
    assert results[0].company_profile_url.endswith("/company/SC123456")
    assert results[1].company_profile_url.endswith("/company/SC%2F654321")


def test_invalid_candidate_rows_are_not_promoted_to_company_identity():
    client = CompaniesHouseClient("key", opener=lambda *a, **k: Response(
        payload([{"company_number": "", "title": "Bad"}, None, item()])))
    results = client.search_companies("bio")
    assert [x.company_number for x in results] == ["SC123456"]


def test_default_client_rejects_redirects_to_protect_runtime_api_key():
    client = CompaniesHouseClient("runtime-key")
    opener = client.opener.__self__
    handler = next(item for item in opener.handlers if isinstance(item, _RejectRedirects))
    request = Request("https://api.company-information.service.gov.uk/search/companies?q=bio")
    assert handler.redirect_request(
        request, None, 302, "Found", {}, "https://attacker.example/collect"
    ) is None


@pytest.mark.parametrize("total", ["100", -1, 1.5, [], {}])
def test_search_rejects_malformed_non_boolean_total_results(total):
    client = CompaniesHouseClient(
        "key",
        opener=lambda *a, **k: Response(payload([item()], total=total)),
        retry_attempts=0,
    )
    with pytest.raises(ValueError, match="total_results"):
        client.search_companies("bio")


@pytest.mark.parametrize("number", ["SC" + chr(10) + "123456", "SC" + chr(9) + "123456", "X" * 65])
def test_search_rejects_control_character_or_oversized_company_number(number):
    client = CompaniesHouseClient(
        "key",
        opener=lambda *a, **k: Response(payload([
            item(number, "Untrusted Company Ltd"),
            item("SC123456", "Valid Company Ltd"),
        ], total=2)),
        retry_attempts=0,
    )
    results = client.search_companies("bio")
    assert [candidate.company_number for candidate in results] == ["SC123456"]
