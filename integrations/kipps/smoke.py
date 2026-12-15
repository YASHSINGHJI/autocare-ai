"""Explicit live check. Creates one synthetic CRM contact and one tag."""

import secrets
from uuid import uuid4

from integrations.kipps.client import KippsClient


def check(condition, operation):
    if not condition:
        raise RuntimeError(f"Unexpected result for {operation}")
    print(f"PASS {operation}")


def main():
    client = KippsClient()
    marker = "AutoCare-QA-" + uuid4().hex
    # North American fictional 555-0100 through 555-0199 range.
    phone = f"+121255501{secrets.randbelow(100):02d}"
    contact = client.create_contact({"first_name": marker, "phone_number": phone})
    check(bool(contact.get("id")), "create contact")
    current = client.get_contact(contact["id"])
    check(current.get("first_name") == marker, "get synthetic contact")
    client.update_contact(contact["id"], {"last_name": "Smoke"})
    check(client.get_contact(contact["id"]).get("last_name") == "Smoke", "patch contact and read back")
    tags = client.list_tags()
    check(isinstance(tags, (list, dict)), "list tags")
    tag = client.create_tag(marker)
    check(bool(tag.get("id")), "create tag")
    check(client.get_tag(tag["id"]).get("name") == marker, "get tag")


if __name__ == "__main__":
    main()
