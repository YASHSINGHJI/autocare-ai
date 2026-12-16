"""Generate a hash-only fixture for a pre-provisioned synthetic contact."""

import argparse
import json
from getpass import getpass
from uuid import UUID

from backend.domain.demo_auth import PinFixture


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("customer_id")
    parser.add_argument("contact_id", type=UUID)
    args = parser.parse_args()
    if not 1 <= len(args.customer_id) <= 128:
        parser.error("Customer ID must contain 1 to 128 characters.")
    pin = getpass("Disposable synthetic customer PIN: ")
    if not 1 <= len(pin) <= 128:
        parser.error("PIN must contain 1 to 128 characters.")
    fixture = PinFixture.from_pin(args.contact_id, pin)
    print(json.dumps({
        args.customer_id: {
            "contact_id": str(fixture.contact_id),
            "salt": fixture.salt.hex(),
            "digest": fixture.digest.hex(),
        },
    }, indent=2))


if __name__ == "__main__":
    main()
