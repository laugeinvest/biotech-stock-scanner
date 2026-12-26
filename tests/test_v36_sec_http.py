import json
from email.message import Message
from urllib.error import HTTPError, URLError
import pytest
import v36.sec_http as sec_http

class FakeResponse:
    def __init__(self, body=b'{"ok":true}'): self.body=body
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self, size=-1): return self.body if size is None or size < 0 else self.body[:size]

def test_transient_429_retries_and_honours_retry_after(monkeypatch):
    calls=[]; sleeps=[]
    headers=Message(); headers["Retry-After"]="2"
    def opener(request,timeout=0):
        calls.append(request)
        if len(calls)==1: raise HTTPError(request.full_url,429,"rate limited",headers,None)
        return FakeResponse()
    monkeypatch.setattr(sec_http.time,"sleep",lambda delay:sleeps.append(delay))
    clock=iter([100.0,101.0,102.0,103.0])
    monkeypatch.setattr(sec_http.time,"monotonic",lambda:next(clock))
    sec_http._LAST_REQUEST=0
    result=sec_http.sec_get_json("https://data.sec.gov/test","Test contact test@example.org",opener,min_interval=0.1,retries=2)
    assert result=={"ok":True}
    assert len(calls)==2 and sleeps==[2.0]

def test_transient_network_error_retries_with_bounded_backoff(monkeypatch):
    calls=[]; sleeps=[]
    def opener(request,timeout=0):
        calls.append(request)
        if len(calls)<3: raise URLError("temporary")
        return FakeResponse()
    monkeypatch.setattr(sec_http.time,"sleep",lambda delay:sleeps.append(delay))
    clock=iter([200.0,201.0,202.0,203.0,204.0,205.0])
    monkeypatch.setattr(sec_http.time,"monotonic",lambda:next(clock))
    sec_http._LAST_REQUEST=0
    result=sec_http.sec_get_json("https://data.sec.gov/test","Test contact test@example.org",opener,min_interval=0.1,retries=2)
    assert result=={"ok":True}
    assert len(calls)==3 and sleeps==[1.0,2.0]

def test_non_retryable_http_error_is_not_retried(monkeypatch):
    calls=[]
    def opener(request,timeout=0):
        calls.append(request)
        raise HTTPError(request.full_url,404,"not found",None,None)
    clock=iter([300.0,301.0])
    monkeypatch.setattr(sec_http.time,"monotonic",lambda:next(clock))
    sec_http._LAST_REQUEST=0
    with pytest.raises(HTTPError):
        sec_http.sec_get_json("https://data.sec.gov/test","Test contact test@example.org",opener,min_interval=0.1,retries=3)
    assert len(calls)==1

def test_invalid_retry_count_rejected():
    with pytest.raises(ValueError):
        sec_http.sec_get_json("https://data.sec.gov/test","Test contact test@example.org",lambda *a,**k:None,retries=-1)



@pytest.mark.parametrize("url", [
    "http://data.sec.gov/test",
    "https://evil.example/test",
    "https://data.sec.gov.evil.example/test",
])
def test_sec_transport_rejects_non_official_or_insecure_urls(url):
    with pytest.raises(ValueError,match="official sec.gov"):
        sec_http.sec_get_json(url,"Test contact test@example.org",lambda *a,**k:None)


@pytest.mark.parametrize("interval", [float("nan"), float("inf"), True, "0.2", 0.01])
def test_sec_transport_rejects_invalid_request_intervals(interval):
    with pytest.raises(ValueError,match="request interval"):
        sec_http.sec_get_json(
            "https://data.sec.gov/test",
            "Test contact test@example.org",
            lambda *a,**k:None,
            min_interval=interval,
        )


def test_sec_transport_rejects_boolean_retry_count_and_non_callable_opener():
    with pytest.raises(ValueError,match="retries"):
        sec_http.sec_get_json(
            "https://data.sec.gov/test",
            "Test contact test@example.org",
            lambda *a,**k:None,
            retries=True,
        )
    with pytest.raises(TypeError,match="opener"):
        sec_http.sec_get_json(
            "https://data.sec.gov/test",
            "Test contact test@example.org",
            opener="not-callable",
        )


def test_sec_user_agent_requires_string_contact():
    with pytest.raises(ValueError,match="must be a string"):
        sec_http.sec_user_agent(123)


def test_sec_transport_rejects_response_over_10_mib_before_json_parse():
    payload = b"x" * (sec_http.MAX_RESPONSE_BYTES + 1)
    sec_http._LAST_REQUEST = 0
    with pytest.raises(ValueError, match="exceeds"):
        sec_http.sec_get_json(
            "https://data.sec.gov/test",
            "Test contact test@example.org",
            lambda *a, **k: FakeResponse(payload),
            min_interval=0.1,
            retries=0,
        )


def test_sec_document_transport_returns_bytes_and_uses_shared_sec_headers():
    captured = {}
    def opener(request, timeout=0):
        captured["url"] = request.full_url
        captured["agent"] = request.get_header("User-agent")
        captured["accept"] = request.get_header("Accept")
        captured["timeout"] = timeout
        return FakeResponse(b"<html>SEC filing</html>")
    sec_http._LAST_REQUEST = 0
    result = sec_http.sec_get_document(
        "https://www.sec.gov/Archives/edgar/data/1/123/example.htm",
        "V36 test contact test@example.org",
        opener,
        min_interval=0.1,
        retries=0,
    )
    assert result == b"<html>SEC filing</html>"
    assert captured == {
        "url": "https://www.sec.gov/Archives/edgar/data/1/123/example.htm",
        "agent": "V36 test contact test@example.org",
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "timeout": 30,
    }


@pytest.mark.parametrize("url", [
    "http://www.sec.gov/Archives/example.htm",
    "https://sec.gov.evil.example/example.htm",
    "https://example.com/Archives/example.htm",
])
def test_sec_document_transport_rejects_non_sec_hosts(url):
    with pytest.raises(ValueError, match="official sec.gov"):
        sec_http.sec_get_document(
            url, "V36 test contact test@example.org", lambda *a, **k: FakeResponse()
        )


def test_sec_document_transport_enforces_response_limit():
    payload = b"x" * (sec_http.MAX_RESPONSE_BYTES + 1)
    sec_http._LAST_REQUEST = 0
    with pytest.raises(ValueError, match="exceeds"):
        sec_http.sec_get_document(
            "https://www.sec.gov/Archives/example.htm",
            "V36 test contact test@example.org",
            lambda *a, **k: FakeResponse(payload),
            min_interval=0.1,
            retries=0,
        )


def test_sec_document_transport_retries_transient_network_failure(monkeypatch):
    calls = []
    sleeps = []
    def opener(request, timeout=0):
        calls.append(request)
        if len(calls) == 1:
            raise URLError("temporary")
        return FakeResponse(b"filing")
    monkeypatch.setattr(sec_http.time, "sleep", lambda delay: sleeps.append(delay))
    clock = iter([400.0, 401.0, 402.0, 403.0])
    monkeypatch.setattr(sec_http.time, "monotonic", lambda: next(clock))
    sec_http._LAST_REQUEST = 0
    result = sec_http.sec_get_document(
        "https://www.sec.gov/Archives/example.htm",
        "V36 test contact test@example.org",
        opener,
        min_interval=0.1,
        retries=1,
    )
    assert result == b"filing"
    assert len(calls) == 2 and sleeps == [1.0]
