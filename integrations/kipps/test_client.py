import json
import unittest
from unittest.mock import patch, MagicMock

from integrations.kipps.client import KippsClient, KippsError


class ClientTests(unittest.TestCase):
    def setUp(self):
        mock = patch("integrations.kipps.client.HTTPSConnection")
        self.transport = mock.start()
        self.addCleanup(mock.stop)
        self.conn = self.transport.return_value
        self.client = KippsClient("fixture", timeout=3)

    def respond(self, status, body=b'{}', retry_after=None):
        response = MagicMock(status=status)
        response.read.return_value = body
        response.getheader.return_value = retry_after
        return response

    def test_verified_routes(self):
        fields = {"last_name": "Sample"}
        cases = [
            (self.client.create_contact, [fields], "POST", "contacts/", fields, 201),
            (self.client.get_contact, ["23"], "GET", "contacts/23/", None, 200),
            (self.client.update_contact, ["23", fields], "PATCH", "contacts/23/", fields, 200),
            (self.client.list_tags, [], "GET", "tags/", None, 200),
            (self.client.create_tag, ["sample"], "POST", "tags/", {"name": "sample"}, 201),
            (self.client.get_tag, ["7"], "GET", "tags/7/", None, 200),
        ]
        for function, args, method, path, payload, status in cases:
            with self.subTest(method=method, path=path):
                self.conn.getresponse.return_value = self.respond(status, b'{"sample":1}')
                self.assertEqual(function(*args), {"sample": 1})
                verb, url, body, headers = self.conn.request.call_args.args
                self.assertEqual((verb, url), (method, "/api/v1/contacts/" + path))
                self.assertEqual(json.loads(body) if body else None, payload)
                self.assertEqual(headers["Authorization"], "Api-Key fixture")
                self.transport.assert_called_with("backend.kipps.ai", timeout=3)
                self.conn.close.assert_called()

    def test_read_retries_rate_limit(self):
        self.conn.getresponse.side_effect = [self.respond(429, retry_after="0"), self.respond(200)]
        self.assertEqual(self.client.list_tags(), {})
        self.assertEqual(self.conn.request.call_count, 2)

    def test_write_timeout_is_ambiguous(self):
        self.conn.getresponse.side_effect = TimeoutError()
        with self.assertRaises(KippsError) as caught:
            self.client.create_contact({})
        self.assertTrue(caught.exception.ambiguous)
        self.assertEqual(self.conn.request.call_count, 1)

    def test_redirect_and_auth_failure_are_terminal(self):
        for status in (302, 401):
            self.conn.getresponse.return_value = self.respond(status, b'sensitive body')
            with self.assertRaises(KippsError) as caught:
                self.client.list_tags()
            self.assertEqual(caught.exception.status, status)
            self.assertNotIn("sensitive", str(caught.exception))
        self.assertEqual(self.conn.request.call_count, 2)

    def test_long_rate_limit_returns_without_early_retry(self):
        self.conn.getresponse.return_value = self.respond(429, retry_after="120")
        with self.assertRaises(KippsError) as caught:
            self.client.list_tags()
        self.assertEqual(caught.exception.retry_after, 120)
        self.assertEqual(self.conn.request.call_count, 1)

    def test_invalid_json_after_write_is_ambiguous(self):
        self.conn.getresponse.return_value = self.respond(201, b'broken')
        with self.assertRaises(KippsError) as caught:
            self.client.create_tag("sample")
        self.assertTrue(caught.exception.ambiguous)

    def test_reject_unsafe_id(self):
        with self.assertRaises(ValueError):
            self.client.get_contact("../tags")
        self.transport.assert_not_called()
