import io
import json
import unittest

from fastapi.testclient import TestClient
from integrations.kipps.diagnostic import create_receiver


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.secret = "s" * 48
        app = create_receiver(self.secret, "+12025550101", "+12025550102", self.output)
        self.client = TestClient(app)
        self.url = "/kipps/sender-probe"
        self.headers = {"Authorization": "Bearer " + self.secret}

    def test_redaction(self):
        response = self.client.post(self.url, headers={**self.headers, "X-Test": "private"},
                                    json={"claimed_number": "+12025550102", "secret-key-name": "private",
                                          "context": {"sender": "12025550101"}})
        self.assertEqual(response.status_code, 200)
        evidence = self.output.getvalue()
        record = json.loads(evidence)
        self.assertEqual(record["receipt"], response.json()["receipt"])
        self.assertEqual(record["body"]["claimed_number"], "string:account-B")
        self.assertEqual(record["body"]["context"]["sender"], "string:account-A")
        for value in ("private", "secret-key-name", self.secret, "1202555010"):
            self.assertNotIn(value, evidence)

    def test_authentication_precedes_capture(self):
        for headers in ({}, {"Authorization": "Bearer invalid"}):
            self.assertEqual(self.client.post(self.url, headers=headers, content=b"private").status_code, 401)
        self.assertNotIn("private", self.output.getvalue())

    def test_boundaries(self):
        for path in ("/docs", "/openapi.json", "/v1/handoffs"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        for body, status in (("bad", 400), ("[]", 400), (" " * 17000, 413)):
            response = self.client.post(self.url, headers={**self.headers, "Content-Type": "application/json"}, content=body)
            self.assertEqual(response.status_code, status)

