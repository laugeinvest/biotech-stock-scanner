import json
from datetime import timezone

from v36.companies_house import CompaniesHouseClient, CompaniesHouseIssuerAdapter


class Response:
    def __init__(self, body):
        self.body = body
    def read(self, size=-1):
        return self.body[:size]
    def close(self):
        pass


def client_with(items):
    body = json.dumps({"items": items, "total_results": len(items)}).encode()
    return CompaniesHouseClient(
        "fixture-key", opener=lambda request, timeout: Response(body), retry_attempts=0
    )


def test_companies_house_adapter_maps_registrar_identity_to_shared_issuer_batch():
    client = client_with([
        {"company_number": " SC123456 ", "title": " Example Therapeutics Ltd ",
         "company_status": "active", "company_type": "ltd"},
        {"company_number": "SC654321", "title": "Second Bio Ltd",
         "company_status": "active", "company_type": "ltd"},
    ])
    batch = CompaniesHouseIssuerAdapter(client, " biotech ").fetch_issuers()

    assert batch.source_name == "UK Companies House Public Data API"
    assert batch.market == "GB"
    assert batch.retrieved_at.tzinfo == timezone.utc
    assert batch.source_url.startswith("https://api.company-information.service.gov.uk/search/companies?")
    assert [issuer.issuer_id for issuer in batch.issuers] == [
        "GB:COMPANIES_HOUSE:SC123456", "GB:COMPANIES_HOUSE:SC654321"
    ]
    assert [issuer.legal_name for issuer in batch.issuers] == [
        "Example Therapeutics Ltd", "Second Bio Ltd"
    ]
    assert all(issuer.domicile == "GB" and issuer.listings == () for issuer in batch.issuers)
    assert batch.discovered_records == 2
    assert any("listing" in warning.lower() for warning in batch.warnings)


def test_companies_house_adapter_preserves_empty_result_as_a_valid_empty_batch():
    batch = CompaniesHouseIssuerAdapter(client_with([]), "biotech").fetch_issuers()
    assert batch.issuers == ()
    assert batch.discovered_records == 0
    assert batch.market == "GB"


def test_companies_house_adapter_requires_client_and_nonempty_query():
    import pytest
    with pytest.raises(TypeError):
        CompaniesHouseIssuerAdapter(object(), "biotech")
    with pytest.raises(ValueError, match="query"):
        CompaniesHouseIssuerAdapter(client_with([]), "  ")
