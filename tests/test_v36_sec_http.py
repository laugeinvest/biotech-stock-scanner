import json
from email.message import Message
from urllib.error import HTTPError, URLError
import pytest
import v36.sec_http as sec_http

class FakeResponse:
    def __init__(self, body=b'{"ok":true}'): self.body=body
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self): return self.body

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
