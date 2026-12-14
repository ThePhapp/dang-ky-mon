from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from enrollment.events import RegistrationEvent
from enrollment.services import RegistrationService
from enrollment.storage import EventConflict, EventStore


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "service.sqlite3"
        self.store = EventStore(self.path)
        self.first = RegistrationEvent("event-1", "SV001", "CSDL", 3)
        self.second = RegistrationEvent("event-2", "SV001", "MMT", 2)

    def test_tuition_accumulates_and_isolates_students(self):
        service = RegistrationService("tuition", self.store)
        self.assertIn("1.500.000 VND", service.handle(self.first))
        self.assertIn("2.500.000 VND", service.handle(self.second))
        self.assertIn("500.000 VND", service.handle(RegistrationEvent("other", "SV002", "MMT", 1)))

    def test_duplicate_after_restart_does_not_increase_tuition(self):
        RegistrationService("tuition", self.store).handle(self.first)
        restarted = RegistrationService("tuition", EventStore(self.path))
        self.assertIn("trùng", restarted.handle(self.first))
        self.assertIn("2.500.000 VND", restarted.handle(self.second))
        self.assertEqual(len(self.store.history()), 2)

    def test_timetable_lists_each_course_once(self):
        service = RegistrationService("timetable", self.store)
        service.handle(self.first)
        self.assertIn("CSDL, MMT", service.handle(self.second))
        repeat_course = RegistrationEvent("event-3", "SV001", "CSDL", 3)
        self.assertEqual(service.handle(repeat_course), "SV SV001: danh sách môn: CSDL, MMT")

    def test_email_is_simulated_once(self):
        service = RegistrationService("email", self.store)
        self.assertIn("Đã gửi email cho SV SV001", service.handle(self.first))
        self.assertIn("trùng", service.handle(self.first))

    def test_conflicting_id_does_not_change_balance(self):
        service = RegistrationService("tuition", self.store)
        service.handle(self.first)
        with self.assertRaises(EventConflict):
            service.handle(RegistrationEvent("event-1", "SV001", "CSDL", 5))
        self.assertEqual(self.store.get("event-1"), self.first)
        self.assertIn("2.500.000 VND", service.handle(self.second))

    def test_history_preserves_unconfirmed_event_for_retry(self):
        self.store.save(self.first)
        self.assertEqual(self.store.history()[0]["confirmed"], 0)
        self.assertEqual(EventStore(self.path).get(self.first.event_id), self.first)
        self.store.mark_confirmed(self.first.event_id)
        self.assertEqual(self.store.history()[0]["confirmed"], 1)

    def test_failure_rolls_back_insert(self):
        with self.assertRaises(RuntimeError):
            with self.store.connection() as db:
                self.store.insert(db, self.first)
                raise RuntimeError("simulated processing failure")
        self.assertEqual(self.store.history(), [])

    def test_custom_unit_price(self):
        self.assertIn("2.100.000 VND", RegistrationService("tuition", self.store, 700_000).handle(self.first))
        for invalid in (0, -1, True):
            with self.subTest(price=invalid), self.assertRaises(ValueError):
                RegistrationService("tuition", self.store, invalid)
