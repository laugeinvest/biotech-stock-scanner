import unittest
from datetime import date
from unittest.mock import Mock
from v35.sources.edinet import EdinetClient

class EdinetAdapterTest(unittest.TestCase):
    def test_requires_api_key(self):
        with self.assertRaises(ValueError):
            EdinetClient("")

    def test_filters_document_types_without_claiming_company_match(self):
        payload = {"results": [
            {"docID":"A1","docTypeCode":"120","filerName":"Example KK","issuerEdinetCode":"E00001"},
            {"docID":"B2","docTypeCode":"350","filerName":"Example Holder"}
        ]}
        rows = EdinetClient.biotech_filing_candidates(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["doc_id"], "A1")
        self.assertEqual(rows[0]["filer_name"], "Example KK")

    def test_date_list_metadata_status_is_checked(self):
        client = EdinetClient("fake-key", min_interval_seconds=0)
        response = Mock()
        response.json.return_value = {"metadata":{"status":"403","message":"bad key"},"results":[]}
        client.session.get = Mock(return_value=response)
        with self.assertRaises(RuntimeError):
            client.list_documents(date(2026, 12, 4))

if __name__ == "__main__": unittest.main()
