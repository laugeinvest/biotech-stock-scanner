import json

import pytest

from v36.companies_house_stream import iter_stream_events, parse_stream_line


def event(timepoint=123, event_type="changed", data=None):
    value = {
        "event": {"timepoint": timepoint, "type": event_type,
                  "published_at": "2026-12-10T01:00:00"},
        "resource_id": "SC123456", "resource_kind": "company-profile#company-profile",
        "resource_uri": "/company/SC123456",
    }
    if data is not None:
        value["data"] = data
    elif event_type == "changed":
        value["data"] = {"company_name": "Example Bio Ltd"}
    return json.dumps(value).encode()


def test_parse_changed_event_preserves_timepoint_and_payload():
    parsed = parse_stream_line(event())
    assert parsed.timepoint == 123
    assert parsed.event_type == "changed"
    assert parsed.resource_id == "SC123456"
    assert parsed.data == {"company_name": "Example Bio Ltd"}


def test_deleted_event_may_omit_data():
    parsed = parse_stream_line(event(event_type="deleted"))
    assert parsed.event_type == "deleted"
    assert parsed.data is None


def test_blank_heartbeat_lines_are_ignored_and_events_remain_ordered():
    parsed = list(iter_stream_events([b"\n", event(10), b"\r\n", event(11)]))
    assert [item.timepoint for item in parsed] == [10, 11]


@pytest.mark.parametrize("timepoint", [True, -1, 1.5, "12", None])
def test_invalid_timepoint_is_rejected(timepoint):
    with pytest.raises(ValueError, match="timepoint"):
        parse_stream_line(event(timepoint))


@pytest.mark.parametrize("payload", [
    b"not-json",
    b"[]",
    json.dumps({"event": {}, "resource_id": "x"}).encode(),
])
def test_malformed_stream_records_fail_closed(payload):
    with pytest.raises(ValueError):
        parse_stream_line(payload)


def test_changed_event_requires_data_object():
    payload = json.loads(event())
    payload.pop("data")
    with pytest.raises(ValueError, match="requires object data"):
        parse_stream_line(json.dumps(payload).encode())


def test_oversized_line_is_rejected_before_json_parsing():
    with pytest.raises(ValueError, match="size limit"):
        parse_stream_line(b" " * 20, max_line_bytes=10)


def test_oversized_crlf_padding_is_rejected_before_trimming():
    # Regression: raw CR/LF terminators must count toward the transport cap.
    with pytest.raises(ValueError, match="size limit"):
        parse_stream_line(b"\r\n" * 6, max_line_bytes=10)


def test_resource_uri_must_be_relative_and_cannot_supply_external_host():
    payload = json.loads(event())
    payload["resource_uri"] = "https://evil.example/collect"
    with pytest.raises(ValueError, match="relative"):
        parse_stream_line(json.dumps(payload).encode())


def test_line_type_and_size_configuration_are_validated():
    with pytest.raises(TypeError):
        parse_stream_line(object())
    with pytest.raises(ValueError):
        parse_stream_line(event(), max_line_bytes=True)


@pytest.mark.parametrize("resource_uri", [
    "//evil.example/collect",
    "/\\\\evil.example\\collect",
    "/company/SC123456\\r\\nHost: evil.example",
    "/company/%2e%2e/admin",
    "/company/%2E%2E/admin",
    "/company/SC123456?next=https://evil.example",
    "/company/SC123456#fragment",
])
def test_resource_uri_rejects_network_paths_backslashes_and_controls(resource_uri):
    payload = json.loads(event())
    payload["resource_uri"] = resource_uri
    with pytest.raises(ValueError, match="safe relative"):
        parse_stream_line(json.dumps(payload).encode())
