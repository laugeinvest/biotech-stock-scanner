import unittest
from unittest.mock import Mock

from v35.sources.esef_index import ESEFIndexClient


class ESEFIndexClientTests(unittest.TestCase):
    def test_extracts_json_api_records_and_normalizes_attributes(self):
        rows = ESEFIndexClient.records({"data": [{
            "id": "filing-1",
            "attributes": {
                "lei": "5493001KJTIIGC8Y1R12",
                "name": "Example SE",
                "country": "DK",
                "period_end": "2025-12-31",
                "package_url": "https://filings.xbrl.org/example.zip",
            },
        }]})
        normalized = ESEFIndexClient.normalize_filing(rows[0])
        self.assertEqual(normalized["lei"], "5493001KJTIIGC8Y1R12")
        self.assertEqual(normalized["entity_name"], "Example SE")
        self.assertEqual(normalized["package_url"], "https://filings.xbrl.org/example.zip")

    def test_links_json_api_entity_to_filing(self):
        payload = {
            "data": [{
                "id": "filing-2",
                "attributes": {"period_end": "2025-12-31", "country": "DK"},
                "relationships": {"entity": {"data": {"type": "entity", "id": "entity-1"}}},
            }],
            "included": [{
                "type": "entity", "id": "entity-1",
                "attributes": {"identifier": "5493001KJTIIGC8Y1R12", "name": "Example Bio A/S"},
            }],
        }
        row = ESEFIndexClient.records(payload)[0]
        normalized = ESEFIndexClient.normalize_filing(row)
        self.assertEqual(normalized["lei"], "5493001KJTIIGC8Y1R12")
        self.assertEqual(normalized["entity_name"], "Example Bio A/S")

    def test_rejects_unknown_index_envelope(self):
        with self.assertRaises(ValueError):
            ESEFIndexClient.records({"unexpected": []})

    def test_download_url_rejects_external_hosts(self):
        client = ESEFIndexClient()
        with self.assertRaises(ValueError):
            client.download_url("https://example.com/evil.zip")

    def test_year_index_fetch_uses_static_index(self):
        client = ESEFIndexClient()
        response = Mock()
        response.raise_for_status = Mock()
        response.json.return_value = [{"id": "x"}]
        client.session.get = Mock(return_value=response)
        self.assertEqual(client.fetch_year_index(2025), [{"id": "x"}])
        self.assertIn("filings-2025.json", client.session.get.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
