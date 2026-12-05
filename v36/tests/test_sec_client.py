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


if __name__ == "__main__":
    unittest.main()
