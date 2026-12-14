import unittest

from enrollment.events import RegistrationEvent


class EventTests(unittest.TestCase):
    def test_json_roundtrip_keeps_original_id(self):
        event = RegistrationEvent.create("SV001", "CSDL", 3)
        self.assertEqual(RegistrationEvent.from_json(event.to_json().encode()), event)
        self.assertNotEqual(event.event_id, RegistrationEvent.create("SV001", "CSDL", 3).event_id)

    def test_rejects_invalid_messages(self):
        for raw in (
            b"not-json", b"[]", b"{}", b"\xff",
            '{"event_id":"a","student_id":"SV01","course_id":"CSDL","credits":true}',
            '{"event_id":"a","student_id":"SV01","course_id":"CSDL","credits":0}',
            '{"event_id":"a","student_id":"SV01","course_id":"CSDL","credits":31}',
            '{"event_id":"a","student_id":"SV01","course_id":"CSDL","credits":1.5}',
            '{"event_id":"a","student_id":" ","course_id":"CSDL","credits":3}',
            '{"event_id":"a","student_id":"SV01","course_id":"CSDL","credits":3,"schema_version":2}',
            '{"event_id":"a","student_id":"SV01","course_id":"CSDL","credits":3,"unknown":1}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                RegistrationEvent.from_json(raw)
