from collections import namedtuple
from unittest import TestCase
from unittest.mock import Mock
from uuid import UUID

from integrations.kipps.projection import ContactsProjection

Projection = namedtuple("Projection", "case_id stage summary generation")
REF = "49aa5530-fa9e-4f82-9541-8ad68ce60ea2"


class ProjectionTests(TestCase):
    def setUp(self):
        self.client = Mock()
        self.adapter = ContactsProjection(self.client, Projection, ("case", "stage", "summary", "gen"))
        self.fields = {"unrelated": "keep"}
        self.client.get_contact.return_value = {"id": REF, "custom_fields": self.fields}
        self.value = Projection(UUID(REF), "RECEIVED", "Synthetic", 1)

    def test_write_and_read(self):
        self.assertIsNone(self.adapter.read(REF))
        self.adapter.write(REF, self.value)
        self.client.update_contact.assert_called_once_with(REF, {"custom_fields": {
            "case": REF, "stage": "RECEIVED", "summary": "Synthetic", "gen": "1", "unrelated": "keep"}})
        self.fields.update(self.client.update_contact.call_args.args[1]["custom_fields"])
        self.assertEqual(self.adapter.read(REF), self.value)

    def test_refuses_newer_or_partial_projection(self):
        self.fields["gen"] = "2"
        with self.assertRaises(ValueError):
            self.adapter.write(REF, self.value)
        self.fields.update(case=REF, stage="CLASSIFIED", summary="Newer")
        with self.assertRaises(ValueError):
            self.adapter.write(REF, self.value)
        self.client.update_contact.assert_not_called()

    def test_refuses_wrong_contact(self):
        with self.assertRaises(ValueError):
            self.adapter.read("synthetic-1")
        self.client.update_contact.assert_not_called()
