"""Kipps Contacts projection adapter for the AutoCare outbox worker."""
import os
import sys
from uuid import UUID

from integrations.kipps.client import KippsClient


class ContactsProjection:
    def __init__(self, client, projection_type, names):
        if len(names) != 4 or len(set(names)) != 4 or not all(name.strip() for name in names):
            raise ValueError("Configure four distinct AutoCare text field names")
        self.client = client
        self.projection_type = projection_type
        self.names = names

    def _fields(self, contact_ref):
        UUID(contact_ref)
        contact = self.client.get_contact(contact_ref)
        if str(contact.get("id")) != contact_ref or not isinstance(contact.get("custom_fields"), dict):
            raise ValueError("Kipps contact or custom fields did not match")
        return contact["custom_fields"]

    def _parse(self, fields):
        if all(name not in fields for name in self.names):
            return None
        values = [fields.get(name) for name in self.names]
        if not all(isinstance(value, str) and value for value in values):
            raise ValueError("Incomplete Kipps projection")
        case_id, stage, summary, generation = values
        if not generation.isascii() or not generation.isdecimal():
            raise ValueError("Invalid Kipps generation")
        return self.projection_type(UUID(case_id), stage, summary, int(generation))

    def read(self, contact_ref):
        return self._parse(self._fields(contact_ref))

    def write(self, contact_ref, projection):
        fields = self._fields(contact_ref)
        current = self._parse(fields)
        if current is not None and current.generation > projection.generation:
            raise ValueError("Kipps has a newer projection")
        values = (str(projection.case_id), projection.stage, projection.summary, str(projection.generation))
        self.client.update_contact(contact_ref, {"custom_fields": {**fields, **dict(zip(self.names, values))}})


def create_adapter():
    # A worker launched with -m owns its Projection dataclass in __main__.
    entry = sys.modules["__main__"]
    if getattr(getattr(entry, "__spec__", None), "name", None) == "backend.worker.crm_sync":
        projection_type = entry.Projection
    else:
        from backend.worker.crm_sync import Projection
        projection_type = Projection
    names = tuple(os.environ[f"KIPPS_FIELD_{key}"] for key in ("CASE_ID", "STAGE", "SUMMARY", "GENERATION"))
    return ContactsProjection(KippsClient(), projection_type, names)
