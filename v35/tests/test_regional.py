import unittest
from unittest.mock import Mock
from v35.sources.regional import (
    CompaniesHouseClient, asx_announcement_search_url,
    sedar_public_profile_search_url,
)


class RegionalConnectorContractTests(unittest.TestCase):
    def test_companies_house_requires_api_key(self):
        with self.assertRaises(ValueError):
            CompaniesHouseClient("")

    def test_companies_house_search_uses_official_endpoint_and_caps_page_size(self):
        client = CompaniesHouseClient("test-key")
        response = Mock()
        response.raise_for_status = Mock()
        response.json.return_value = {"items": [{"company_number": "01234567"}]}
        client.session.get = Mock(return_value=response)
        rows = client.search_companies("biotech", items_per_page=500)
        self.assertEqual(rows[0]["company_number"], "01234567")
        args, kwargs = client.session.get.call_args
        self.assertEqual(args[0], "https://api.company-information.service.gov.uk/search/companies")
        self.assertEqual(kwargs["params"]["items_per_page"], 100)

    def test_companies_house_identity_uses_company_number(self):
        profile = {"company_number": "01234567", "company_name": "Example Bio Ltd",
                   "company_status": "active", "jurisdiction": "england-wales"}
        normalized = CompaniesHouseClient.normalize_issuer(profile)
        self.assertEqual(normalized["issuer_id"], "GB:CH:01234567")
        self.assertEqual(normalized["legal_name"], "Example Bio Ltd")

    def test_sedar_and_asx_links_point_to_official_public_discovery(self):
        self.assertTrue(sedar_public_profile_search_url("Example").startswith(
            "https://www.sedarplus.ca/landingpage/"))
        self.assertTrue(asx_announcement_search_url("ABC").startswith(
            "https://www.asx.com.au/markets/trade-our-cash-market/announcements"))


if __name__ == "__main__":
    unittest.main()
