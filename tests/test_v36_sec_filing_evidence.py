import pytest

from v36.sec_filing_evidence import (
    MAX_FILING_BYTES,
    extract_pipeline_disclosure_evidence,
)
from v36.sec_submissions import SecFiling


def filing():
    return SecFiling(
        cik="0001831868",
        accession_number="0001437749-26-036392",
        form="10-Q",
        filing_date="2026-11-12",
        primary_document="quarterly.htm",
        primary_doc_url=(
            "https://www.sec.gov/Archives/edgar/data/1831868/"
            "000143774926036392/quarterly.htm"
        ),
    )


def test_extracts_pipeline_evidence_from_visible_sec_html():
    body = (
        b"<html><script>Phase III antibody pipeline</script>"
        b"<p>Our investigational antibody product candidate is in Phase II "
        b"clinical development for treatment of the disease.</p></html>"
    )
    result = extract_pipeline_disclosure_evidence(filing(), body, "2026-12-26")
    assert len(result) == 1
    item = result[0]
    assert item.issuer_id == "sec-cik-0001831868"
    assert item.evidence_type == "PIPELINE_DISCLOSURE"
    assert item.verified is True
    assert item.source_url == filing().primary_doc_url
    assert "investigational" in item.detail.lower()


def test_plain_text_pipeline_disclosure_is_supported():
    body = b"Our drug candidate is in preclinical development as a treatment."
    result = extract_pipeline_disclosure_evidence(filing(), body, "2026-12-26")
    assert len(result) == 1


@pytest.mark.parametrize(
    "body",
    [
        b"Our software product pipeline includes three new enterprise releases.",
        b"We sell an approved drug and report quarterly revenue.",
        b"Our pipeline includes several new software products.",
        b"",
    ],
)
def test_non_pipeline_or_non_therapeutic_text_does_not_create_evidence(body):
    assert extract_pipeline_disclosure_evidence(filing(), body, "2026-12-26") == ()


def test_script_and_style_content_is_not_used_as_evidence():
    body = (
        b"<html><script>drug candidate pipeline treatment</script>"
        b"<style>.drug { color: red }</style><p>We sell accounting software.</p></html>"
    )
    assert extract_pipeline_disclosure_evidence(filing(), body, "2026-12-26") == ()


def test_rejects_non_filing_input_and_non_bytes_body():
    with pytest.raises(TypeError):
        extract_pipeline_disclosure_evidence(object(), b"drug candidate therapy", "2026-12-26")
    with pytest.raises(TypeError):
        extract_pipeline_disclosure_evidence(filing(), "drug candidate therapy", "2026-12-26")


def test_rejects_noncanonical_date():
    with pytest.raises(ValueError, match="canonical ISO date"):
        extract_pipeline_disclosure_evidence(filing(), b"", "26-12-2026")


def test_rejects_oversized_filing_body():
    with pytest.raises(ValueError, match="size limit"):
        extract_pipeline_disclosure_evidence(
            filing(), b"x" * (MAX_FILING_BYTES + 1), "2026-12-26"
        )



def test_html_parser_value_error_is_sanitized(monkeypatch):
    import v36.sec_filing_evidence as module

    def reject_malformed_markup(self, _data):
        raise ValueError("private parser payload must not appear")

    monkeypatch.setattr(module._VisibleText, "feed", reject_malformed_markup)
    with pytest.raises(ValueError, match="HTML parser rejected malformed document") as error:
        module.extract_pipeline_disclosure_evidence(
            filing(), b"<html><p>ordinary text</p></html>", "2026-12-26"
        )
    assert "private parser payload" not in str(error.value)


def test_pipeline_and_therapeutic_terms_must_share_the_same_paragraph():
    body = (
        b"<html><p>Our pipeline includes several platform initiatives.</p>"
        b"<p>Separately, we sell an approved therapeutic drug.</p></html>"
    )
    assert extract_pipeline_disclosure_evidence(
        filing(), body, "2026-12-26"
    ) == ()


def test_same_paragraph_pipeline_and_therapeutic_terms_remain_evidence():
    body = (
        b"<html><p>Our investigational antibody product candidate is in Phase II "
        b"clinical development for treatment of the disease.</p></html>"
    )
    result = extract_pipeline_disclosure_evidence(
        filing(), body, "2026-12-26"
    )
    assert len(result) == 1
    assert "investigational" in result[0].detail.lower()


def test_future_filed_document_cannot_create_as_of_evidence():
    from dataclasses import replace

    future = replace(filing(), filing_date="2026-12-27")
    body = b"Our investigational antibody product candidate is in Phase II clinical development for treatment."

    assert extract_pipeline_disclosure_evidence(
        future, body, "2026-12-26"
    ) == ()


@pytest.mark.parametrize("filing_date", ["2026-2-1", "2026-02-30", None])
def test_invalid_filing_date_is_rejected(filing_date):
    from dataclasses import replace

    malformed = replace(filing(), filing_date=filing_date)
    with pytest.raises(ValueError, match="filing_date must be a canonical ISO date"):
        extract_pipeline_disclosure_evidence(
            malformed, b"Our investigational drug candidate is in Phase II treatment development.", "2026-12-26"
        )


def test_table_cells_are_separated_before_pipeline_evidence_matching():
    body = (
        b"<table><tr><td>Our pipeline includes several development programs.</td>"
        b"<td>Separately, we sell an approved therapeutic drug.</td></tr></table>"
    )
    assert extract_pipeline_disclosure_evidence(
        filing(), body, "2026-12-26"
    ) == ()


def test_pipeline_and_therapeutic_context_in_one_table_cell_remain_evidence():
    body = (
        b"<table><tr><td>Our investigational antibody product candidate is in "
        b"Phase II clinical development for treatment of the disease.</td></tr></table>"
    )
    result = extract_pipeline_disclosure_evidence(
        filing(), body, "2026-12-26"
    )
    assert len(result) == 1
    assert result[0].evidence_type == "PIPELINE_DISCLOSURE"
