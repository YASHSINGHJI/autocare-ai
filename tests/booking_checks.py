"""Acceptance assertions over independent observations from committed fixtures."""

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class BookingObservation:
    # Collect IDs for the winning complaint/slot, starting from a fresh fixture.
    active_appointments: tuple[str, ...]
    booking_events: int
    booking_receipts: int
    reminder_appointments: tuple[str, ...]


def check_single_booking(test, appointment_id, observed):
    test.assertTrue(appointment_id)
    test.assertEqual(observed.active_appointments, (appointment_id,))
    test.assertEqual(observed.booking_events, 1)
    test.assertEqual(observed.booking_receipts, 1)
    test.assertEqual(observed.reminder_appointments, (appointment_id,))


def check_slot_race(test, outcomes):
    test.assertEqual(Counter(outcomes), {"booked": 1, "slot_taken": 1})