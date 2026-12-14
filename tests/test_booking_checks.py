import unittest
from dataclasses import replace

from booking_checks import BookingObservation, check_single_booking, check_slot_race


class BookingHarnessTests(unittest.TestCase):
    def setUp(self):
        self.booking = BookingObservation(("appt-A",), 1, 1, ("appt-A",))

    def test_single_committed_booking(self):
        check_single_booking(self, "appt-A", self.booking)

    def test_detects_partial_or_duplicate_effects(self):
        for change in (
            {"active_appointments": ("appt-A", "appt-B")},
            {"booking_events": 0},
            {"booking_receipts": 2},
            {"reminder_appointments": ("appt-A", "appt-A")},
            {"reminder_appointments": ("appt-B",)},
        ):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                check_single_booking(self, "appt-A", replace(self.booking, **change))

    def test_either_caller_can_win(self):
        for outcomes in (["booked", "slot_taken"], ["slot_taken", "booked"]):
            check_slot_race(self, outcomes)

    def test_detects_double_booking_and_unrelated_failure(self):
        for outcomes in (["booked", "booked"], ["booked", "timeout"]):
            with self.subTest(outcomes=outcomes), self.assertRaises(AssertionError):
                check_slot_race(self, outcomes)