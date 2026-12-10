import json
from urllib.error import HTTPError
from email.message import Message
import pytest

from v36.fca_firds import FcaFirdsIndexClient, FIRDS_INDEX


class Response:
    def __init__(self, value):
        self.body = json.dumps(value).encode()
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, size=-1): return self.body if size < 0 else self.body[:size]


def hit(name="FULL.xml", kind="FULINS"):
    return {"_source": {
        "file_type": kind, "file_name": name,
        "download_link": "https://data.fca.org.uk/artefacts/FIRDS/example.zip",
        "publication_date": "2026-12-09", "last_refreshed": "2026-12-09T08:00:00Z"
    }}


def test_index_paginates_with_bounded_page_size_and_preserves_metadata():
    calls = []
    def opener(request, timeout):
        calls.append((request.full_url, timeout))
        offset = len(calls) - 1
        rows = [hit(f"{offset}.xml")] if offset < 2 else []
        return Response({"hits": {"hits": rows}})
    client = FcaFirdsIndexClient(opener=opener, page_size=1, max_pages=3)
    result = client.list_files("file_type:FULINS")
    assert len(result) == 2
    assert result[0].file_type == "FULINS"
    assert result[0].download_link.startswith("https://data.fca.org.uk/")
    assert len(calls) == 3
    assert all(timeout == 20 for _, timeout in calls)
    assert "from=0" in calls[0][0] and "size=1" in calls[0][0]
    assert "from=1" in calls[1][0]


def test_index_rejects_untrusted_download_host():
    payload = {"hits": {"hits": [hit()]}}
    payload["hits"]["hits"][0]["_source"]["download_link"] = "https://evil.example/file.zip"
    client = FcaFirdsIndexClient(opener=lambda *a, **k: Response(payload))
    with pytest.raises(ValueError, match="official FCA data host"):
        client.list_files("file_type:FULINS")


def test_index_rejects_oversized_response():
    client = FcaFirdsIndexClient(opener=lambda *a, **k: Response({"hits": {"hits": []}}),
                                 max_bytes=2)
    with pytest.raises(ValueError, match="byte limit"):
        client.list_files("file_type:FULINS")


def test_index_rejects_malformed_hit_and_bad_query():
    client = FcaFirdsIndexClient(opener=lambda *a, **k: Response({"hits": {"hits": [{}]}}))
    with pytest.raises(ValueError, match="missing _source"):
        client.list_files("file_type:FULINS")
    with pytest.raises(ValueError, match="query"):
        client.list_files(" ")


def test_index_retries_transient_http_error():
    calls, sleeps = [], []
    headers = Message()
    def opener(request, timeout):
        calls.append(request)
        if len(calls) == 1:
            raise HTTPError(request.full_url, 503, "busy", headers, None)
        return Response({"hits": {"hits": []}})
    client = FcaFirdsIndexClient(opener=opener, sleep=sleeps.append)
    assert client.list_files("file_type:FULINS") == ()
    assert len(calls) == 2 and sleeps == [1]


def test_index_enforces_official_api_host():
    client = FcaFirdsIndexClient(opener=lambda *a, **k: Response({}))
    with pytest.raises(ValueError, match="official FCA API host"):
        client._get_page("https://example.org/index")


@pytest.mark.parametrize("url", [
    "https://user@api.data.fca.org.uk/fca_data_firds_files",
    "https://api.data.fca.org.uk:444/fca_data_firds_files",
    "https://api.data.fca.org.uk:443@evil.example/fca_data_firds_files",
])
def test_index_rejects_noncanonical_authority(url):
    with pytest.raises(ValueError, match="canonical official FCA API authority"):
        FcaFirdsIndexClient._validate_url(url)


@pytest.mark.parametrize("url", [
    "https://user@data.fca.org.uk/file.zip",
    "https://data.fca.org.uk:444/file.zip",
])
def test_index_rejects_noncanonical_download_authority(url):
    payload = {"hits": {"hits": [hit()]}}
    payload["hits"]["hits"][0]["_source"]["download_link"] = url
    client = FcaFirdsIndexClient(opener=lambda *a, **k: Response(payload))
    with pytest.raises(ValueError, match="canonical official FCA data authority"):
        client.list_files("file_type:FULINS")


@pytest.mark.parametrize("url", [
    "https://data.fca.org.uk/other/example.zip",
    "https://data.fca.org.uk/artefacts/FIRDS/../other.zip",
    "https://data.fca.org.uk/artefacts/FIRDS/%2e%2e/other.zip",
    "https://data.fca.org.uk/artefacts/FIRDS/example.zip?redirect=https://evil.example",
    "https://data.fca.org.uk/artefacts/FIRDS/example.zip#external",
    r"https://data.fca.org.uk/artefacts/FIRDS/foo\bar.zip",
])
def test_index_rejects_noncanonical_firds_artifact_paths(url):
    payload = {"hits": {"hits": [hit()]}}
    payload["hits"]["hits"][0]["_source"]["download_link"] = url
    client = FcaFirdsIndexClient(opener=lambda *a, **k: Response(payload))
    with pytest.raises(ValueError, match="canonical HTTPS FCA artefact authority"):
        client.list_files("file_type:FULINS")
