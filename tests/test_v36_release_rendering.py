import json
import pytest
from v36.report import build_scan_report, render_markdown


@pytest.mark.parametrize("sources,warnings,status", [
    ({}, (), "PARTIAL_ANALYSIS"),
    ({"SEC": "FAILED"}, (), "PARTIAL_ANALYSIS"),
    ({"SEC": "SUCCESS"}, ("missing stage",), "PARTIAL_ANALYSIS"),
    ({"SEC": "COMPLETE"}, (), "NO_CANDIDATES"),
])
def test_empty_scan_json_and_markdown_agree(sources, warnings, status):
    payload = json.loads(json.dumps(build_scan_report("2027-01-01", [], sources, warnings)))
    assert payload["candidate_count"] == 0
    assert payload["status"] == status
    assert f"**Status:** {status}" in render_markdown(payload)
