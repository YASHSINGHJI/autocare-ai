from collections import namedtuple
from datetime import UTC, datetime
import os
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from integrations.kipps.client import KippsError
from integrations.kipps.followups import KippsFollowupAdapter, create_adapter

Consent = namedtuple("Consent", "allowed destination language", defaults=(None, None))
DispatchResult = namedtuple("DispatchResult", "status provider_ref", defaults=(None,))
Followup = namedtuple("Followup", "job_id complaint_id appointment_id kind destination language starts_at")
REF = "49aa5530-fa9e-4f82-9541-8ad68ce60ea2"


class FollowupAdapterTests(TestCase):
    def setUp(self):
        self.client = Mock()
        self.adapter = KippsFollowupAdapter(
            self.client,
            {
                "REMIND": "https://backend.kipps.ai/campaign/webhook/c1/n1/inbound/",
                "CONFIRM": "https://backend.kipps.ai/campaign/webhook/c1/n2/inbound/",
            },
            consent_type=Consent,
            result_type=DispatchResult,
            api_key="synthetic-key",
        )
        self.request = Followup(
            job_id=uuid4(),
            complaint_id=uuid4(),
            appointment_id=uuid4(),
            kind="REMIND",
            destination="+919876543210",
            language="hi",
            starts_at=datetime(2026, 12, 21, 10, 0, tzinfo=UTC),
        )

    def test_lookup_parses_consent_destination_and_language(self):
        self.client.get_contact.return_value = {
            "id": REF,
            "phone_number": "+919876543210",
            "custom_fields": {"whatsapp_consent": "opted_in", "preferred_language": "hi"},
        }
        self.assertEqual(
            self.adapter.lookup(REF),
            Consent(allowed=True, destination="+919876543210", language="hi"),
        )

    def test_lookup_parses_opt_out_and_errors(self):
        self.client.get_contact.return_value = {
            "id": REF,
            "phone_number": "+919876543210",
            "custom_fields": {"whatsapp_consent": "opted_out", "preferred_language": "en"},
        }
        self.assertEqual(
            self.adapter.lookup(REF),
            Consent(allowed=False, destination="+919876543210", language="en"),
        )

        self.client.get_contact.side_effect = KippsError("boom", status=503)
        self.assertEqual(self.adapter.lookup(REF), Consent(allowed=None))

        self.client.get_contact.side_effect = None
        self.client.get_contact.return_value = {"id": str(uuid4()), "custom_fields": {}}
        self.assertEqual(self.adapter.lookup(REF), Consent(allowed=None))

    def test_send_outcome_mapping(self):
        with patch.object(self.adapter, "_post_trigger", return_value=(202, b'{"execution_id":"run-123"}')):
            self.assertEqual(self.adapter.send(self.request), DispatchResult("ACCEPTED", "run-123"))

        with patch.object(self.adapter, "_post_trigger", return_value=(200, b"{}")):
            self.assertEqual(self.adapter.send(self.request), DispatchResult("UNKNOWN", None))

        with patch.object(self.adapter, "_post_trigger", return_value=(200, b"not-json")):
            self.assertEqual(self.adapter.send(self.request), DispatchResult("UNKNOWN", None))

        with patch.object(self.adapter, "_post_trigger", return_value=(429, b"rate limited")):
            self.assertEqual(self.adapter.send(self.request), DispatchResult("RETRY", None))

        with patch.object(self.adapter, "_post_trigger", return_value=(400, b"bad payload")):
            self.assertEqual(self.adapter.send(self.request), DispatchResult("FAILED", None))

        with patch.object(self.adapter, "_post_trigger", return_value=(502, b"bad gateway")):
            self.assertEqual(self.adapter.send(self.request), DispatchResult("UNKNOWN", None))

        with patch.object(self.adapter, "_post_trigger", side_effect=TimeoutError("timed out")):
            self.assertEqual(self.adapter.send(self.request), DispatchResult("UNKNOWN", None))

    def test_create_adapter_reads_environment(self):
        env = {
            "KIPPS_API_KEY": "synthetic-key",
            "KIPPS_WORKFLOW_TRIGGER_URL": "https://backend.kipps.ai/campaign/webhook/c1/inbound/",
            "KIPPS_DEFAULT_LANGUAGE": "en",
        }
        with patch.dict(os.environ, env, clear=False):
            adapter = create_adapter()
        self.assertEqual(
            adapter.trigger_urls,
            {
                "REMIND": "https://backend.kipps.ai/campaign/webhook/c1/inbound/",
                "CONFIRM": "https://backend.kipps.ai/campaign/webhook/c1/inbound/",
            },
        )
        self.assertEqual(adapter.default_language, "en")
