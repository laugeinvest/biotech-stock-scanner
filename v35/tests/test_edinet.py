import unittest
from io import BytesIO
from zipfile import ZipFile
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


    def test_parses_edinet_utf16_tab_delimited_xbrl_csv(self):
        buffer = BytesIO()
        csv_text = "Element ID\\tContext ID\\tValue\\tUnit ID\\tDecimals\\n"
        csv_text += "jpcrp_cor:Revenue\\tCurrentYearDuration\\t12345\\tJPY\\t0\\n"
        with ZipFile(buffer, "w") as archive:
            archive.writestr("XBRL_TO_CSV/PublicDoc/facts.csv",
                             csv_text.encode("utf-16"))
        rows = EdinetClient.parse_xbrl_csv_zip(buffer.getvalue())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Element ID"], "jpcrp_cor:Revenue")
        self.assertEqual(rows[0]["Value"], "12345")
        self.assertEqual(rows[0]["Unit ID"], "JPY")

    def test_rejects_edinet_zip_without_csv(self):
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("readme.txt", "no facts")
        with self.assertRaises(RuntimeError):
            EdinetClient.parse_xbrl_csv_zip(buffer.getvalue())

    def test_metadata_rows_convert_to_japan_issuer_records_with_jcn_identity(self):
        rows = EdinetClient.biotech_filing_candidates({"results": [{
            "docID": "S100TEST",
            "docTypeCode": "120",
            "edinetCode": "E01234",
            "issuerEdinetCode": "E01234",
            "secCode": "12340",
            "JCN": "1234567890123",
            "filerName": "Example Bio KK",
            "docDescription": "Annual securities report",
        }]})
        records = EdinetClient.to_issuer_records(
            rows, date(2026, 12, 4), "2026-12-04T12:00:00Z")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].issuer.issuer_id, "JP_CORP:1234567890123")
        self.assertEqual(records[0].listing.ticker, "12340")
        self.assertIsNone(records[0].listing.exchange_mic)
        self.assertEqual(records[0].listing.currency, "JPY")
        self.assertEqual(records[0].listing.listing_type, "EDINET_SECURITY_CODE")
        self.assertIn("date=2026-12-04", records[0].evidence.source_url)

    def test_edinet_code_is_fallback_identity_when_jcn_missing(self):
        rows = [{"filer_name": "Example Bio KK", "edinet_code": "E01234",
                 "security_code": "12340"}]
        records = EdinetClient.to_issuer_records(rows, date(2026, 12, 4))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].issuer.issuer_id, "EDINET:E01234")

    def test_invalid_jcn_metadata_is_skipped(self):
        rows = [{"filer_name": "Example Bio KK", "edinet_code": "E01234",
                 "corporate_number": "123", "security_code": "12340"}]
        self.assertEqual(EdinetClient.to_issuer_records(rows, date(2026, 12, 4)), [])

if __name__ == "__main__": unittest.main()
