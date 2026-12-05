import unittest
from unittest.mock import Mock

from v36.sec_client import SecEdgarClient, SecRequestError


class FakeResponse:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {"ok": True}
        self.headers = headers or {}

    def json(self):
        return self._payload


class SecEdgarClientTests(unittest.TestCase):
    def test_requires_descriptive_contact_user_agent(self):
        with self.assertRaises(ValueError):
            SecEdgarClient("scanner")

    def test_normalizes_cik_and_sets_user_agent(self):
        session = Mock()
        session.headers = {}
        session.get.return_value = FakeResponse(payload={"cik": "0000078003"})
        client = SecEdgarClient("V36 Research Scanner contact@example.org",
                                session=session, min_interval_seconds=0)
        data = client.submissions("78003")
        self.assertEqual(data["cik"], "0000078003")
        self.assertIn("contact@example.org", session.headers["User-Agent"])
        self.assertIn("CIK0000078003.json", session.get.call_args.args[0])

    def test_retries_rate_limit_then_succeeds(self):
        session = Mock()
        session.headers = {}
        session.get.side_effect = [
            FakeResponse(status=429, headers={"Retry-After": "0"}),
            FakeResponse(payload={"facts": {}}),
        ]
        client = SecEdgarClient("V36 Research Scanner contact@example.org",
                                session=session, min_interval_seconds=0,
                                sleep=lambda _: None)
        self.assertEqual(client.companyfacts(78003), {"facts": {}})
        self.assertEqual(session.get.call_count, 2)

    def test_does_not_retry_not_found(self):
        session = Mock()
        session.headers = {}
        session.get.return_value = FakeResponse(status=404)
        client = SecEdgarClient("V36 Research Scanner contact@example.org",
                                session=session, min_interval_seconds=0,
                                sleep=lambda _: None)
        with self.assertRaises(SecRequestError):
            client.companyfacts(78003)
        self.assertEqual(session.get.call_count, 1)

    def test_rejects_bad_cik(self):
        session = Mock()
        session.headers = {}
        client = SecEdgarClient("V36 Research Scanner contact@example.org",
                                session=session, min_interval_seconds=0)
        with self.assertRaises(ValueError):
            client.submissions("PFE")

    def test_returns_periodic_filings_newest_first_and_excludes_8k(self):
        submissions = {"filings": {"recent": {
            "form": ["10-Q", "8-K", "10-Q"],
            "filingDate": ["2026-08-10", "2026-11-15", "2026-11-12"],
            "accessionNumber": ["0001831868-26-000010", "0001831868-26-000020", "0001831868-26-000030"],
            "primaryDocument": ["older.htm", "event.htm", "latest.htm"],
            "reportDate": ["2026-06-30", "2026-11-15", "2026-09-30"],
        }}}
        records = SecEdgarClient.periodic_filing_records(submissions)
        self.assertEqual([x["primary_document"] for x in records], ["latest.htm", "older.htm"])


    def test_selects_latest_periodic_filing_and_primary_document(self):
        submissions = {"filings": {"recent": {
            "form": ["10-Q", "8-K", "10-Q"],
            "filingDate": ["2026-08-10", "2026-11-15", "2026-11-12"],
            "accessionNumber": ["0001831868-26-000010", "0001831868-26-000020", "0001831868-26-000030"],
            "primaryDocument": ["older.htm", "event.htm", "latest.htm"],
            "reportDate": ["2026-06-30", "2026-11-15", "2026-09-30"],
        }}}
        record = SecEdgarClient.latest_periodic_filing_record(submissions)
        self.assertEqual(record["primary_document"], "latest.htm")
        self.assertEqual(record["form"], "10-Q")

    def test_builds_sec_archive_document_url_safely(self):
        client = SecEdgarClient("V36 Research Scanner contact@example.org",
                                session=Mock(), min_interval_seconds=0)
        url = client.filing_document_url("1831868", "0001831868-26-000030", "latest.htm")
        self.assertEqual(url, "https://www.sec.gov/Archives/edgar/data/1831868/000183186826000030/latest.htm")
        with self.assertRaises(ValueError):
            client.filing_document_url("1831868", "0001831868-26-000030", "../evil.htm")

    def test_downloads_latest_primary_document(self):
        session = Mock()
        session.headers = {}
        response = FakeResponse(payload={})
        response.text = "<html>Inline XBRL filing</html>"
        session.get.return_value = response
        client = SecEdgarClient("V36 Research Scanner contact@example.org",
                                session=session, min_interval_seconds=0)
        filing = {"accession": "0001831868-26-000030", "primary_document": "latest.htm"}
        body = client.filing_document("1831868", filing)
        self.assertIn("Inline XBRL", body)
        self.assertIn("/000183186826000030/latest.htm", session.get.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
