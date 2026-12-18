from datetime import UTC, datetime, time, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.dialects.postgresql import insert

from backend.config import local_database_url, service_timezone
from backend.persistence.database import make_engine
from backend.persistence.models import Contact, Slot, Vehicle

CONTACTS = tuple(UUID(f"00000000-0000-4000-8000-00000000000{i}") for i in (1, 2))
VEHICLES = tuple(UUID(f"00000000-0000-4000-8000-00000000010{i}") for i in (1, 2))


def seed() -> None:
    engine = make_engine(local_database_url())
    zone = service_timezone()
    first_day = datetime.now(zone).date() + timedelta(days=1)
    try:
        with engine.begin() as conn:
            for index, (contact, vehicle) in enumerate(zip(CONTACTS, VEHICLES, strict=True), 1):
                conn.execute(insert(Contact).values(id=contact, kipps_contact_id=f"synthetic-{index}")
                             .on_conflict_do_nothing(index_elements=[Contact.id]))
                conn.execute(insert(Vehicle).values(id=vehicle, contact_id=contact,
                                                    display_label=f"Synthetic vehicle {index}")
                             .on_conflict_do_nothing(index_elements=[Vehicle.id]))
            for offset in range(7):
                day = first_day + timedelta(days=offset)
                for hour in (9, 10, 11):
                    local_start = datetime.combine(day, time(hour), zone)
                    utc_start = local_start.astimezone(UTC)
                    starts_at = utc_start - timedelta(minutes=utc_start.minute % 30,
                                                       seconds=utc_start.second)
                    conn.execute(insert(Slot).values(
                        id=uuid5(NAMESPACE_URL, f"autocare-local-bay/{starts_at.isoformat()}"),
                        service_resource="synthetic-bay",
                        starts_at=starts_at, ends_at=starts_at + timedelta(minutes=30),
                    ).on_conflict_do_nothing(index_elements=[Slot.service_resource, Slot.starts_at]))
    finally:
        engine.dispose()
    print(f"Synthetic vehicle IDs: {', '.join(map(str, VEHICLES))}")
    print(f"First slot date: {first_day.isoformat()} ({zone.key})")


if __name__ == "__main__":
    seed()
