from io import BytesIO
from zipfile import ZipFile

import pytest

from v36.dart_documents import extract_dart_xbrl_members, parse_dart_xbrl_members


def _archive(entries):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, payload in entries:
            archive.writestr(name, payload)
    return output.getvalue()


def test_dart_extractor_selects_only_xml_and_xbrl_members():
    xml = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance">
      <context id="c1"><entity><identifier scheme="https://example.test">1</identifier></entity>
        <period><instant>2026-09-30</instant></period></context>
      <unit id="KRW"><measure>iso4217:KRW</measure></unit>
      <ifrs-full:CashAndCashEquivalents xmlns:ifrs-full="https://xbrl.ifrs.org/taxonomy/2025-03-27/ifrs-full"
        contextRef="c1" unitRef="KRW">12345</ifrs-full:CashAndCashEquivalents>
    </xbrl>"""
    archive = _archive([
        ("reports/main.xbrl", xml),
        ("reports/notes.xml", b"<notes/>"),
        ("images/chart.jpg", b"not xml"),
    ])
    members = extract_dart_xbrl_members(archive)
    assert set(members) == {"reports/main.xbrl", "reports/notes.xml"}


def test_dart_parser_preserves_receipt_and_member_provenance():
    xml = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance">
      <context id="c1"><entity><identifier scheme="https://example.test">1</identifier></entity>
        <period><instant>2026-09-30</instant></period></context>
      <unit id="KRW"><measure>iso4217:KRW</measure></unit>
      <example:cash xmlns:example="urn:example:taxonomy" contextRef="c1" unitRef="KRW">12345</example:cash>
    </xbrl>"""
    parsed = parse_dart_xbrl_members(
        {"reports/main.xbrl": xml}, "20261205000001"
    )
    assert len(parsed) == 1
    assert parsed[0].facts[0].raw_value == "12345"
    assert parsed[0].facts[0].source_url.endswith(
        "?rcept_no=20261205000001#reports/main.xbrl"
    )


@pytest.mark.parametrize(
    "entries",
    [
        [("../escape.xbrl", b"<xbrl/>")],
        [("/absolute.xbrl", b"<xbrl/>")],
        [("folder\\\\escape.xbrl", b"<xbrl/>")],
    ],
)
def test_dart_extractor_rejects_unsafe_member_paths(entries):
    with pytest.raises(ValueError, match="unsafe member path"):
        extract_dart_xbrl_members(_archive(entries))


def test_dart_extractor_enforces_expanded_and_per_member_limits():
    archive = _archive([("large.xbrl", b"<xbrl>" + b"x" * 100 + b"</xbrl>")])
    with pytest.raises(ValueError, match="member exceeds"):
        extract_dart_xbrl_members(archive, max_expanded_bytes=1000, max_member_bytes=20)
    with pytest.raises(ValueError, match="expanded size"):
        extract_dart_xbrl_members(archive, max_expanded_bytes=20, max_member_bytes=1000)


@pytest.mark.parametrize("receipt", ["", "123", "2026120500000x", "../20261205000001"])
def test_dart_parser_rejects_invalid_receipt_numbers(receipt):
    with pytest.raises(ValueError, match="14 digits"):
        parse_dart_xbrl_members({"one.xbrl": b"<xbrl/>"}, receipt)


def test_dart_parser_rejects_empty_or_wrongly_typed_members():
    with pytest.raises(ValueError, match="members are required"):
        parse_dart_xbrl_members({}, "20261205000001")
    with pytest.raises(ValueError, match="payloads must be bytes"):
        parse_dart_xbrl_members(
            {"one.xbrl": "not bytes"}, "20261205000001"
        )


def test_dart_client_end_to_end_downloads_archive_and_parses_fact_with_provenance():
    from v36.dart import DartClient

    xml = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance">
      <context id="c1"><entity><identifier scheme="https://example.test">1</identifier></entity>
        <period><instant>2026-09-30</instant></period></context>
      <unit id="KRW"><measure>iso4217:KRW</measure></unit>
      <example:cash xmlns:example="urn:example:taxonomy" contextRef="c1" unitRef="KRW">12345</example:cash>
    </xbrl>"""
    payload = _archive([("reports/main.xbrl", xml)])

    class Response:
        def read(self, size=-1):
            return payload
        def close(self):
            pass

    seen = []
    client = DartClient(
        "runtime-secret",
        opener=lambda request, timeout: (seen.append(request.full_url) or Response()),
    )
    documents = client.parse_filing_xbrl("20261205000001")

    assert len(documents) == 1
    assert documents[0].facts[0].raw_value == "12345"
    assert "rcept_no=20261205000001" in seen[0]
    assert documents[0].facts[0].source_url.endswith(
        "?rcept_no=20261205000001#reports/main.xbrl"
    )
