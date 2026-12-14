"""SQLite history and transactional, persistent deduplication per service."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3

from enrollment.events import RegistrationEvent


class EventConflict(ValueError):
    """An event ID was reused with a different payload."""


class EventStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    student_id TEXT NOT NULL,
                    course_id TEXT NOT NULL,
                    credits INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    confirmed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def insert(db, event: RegistrationEvent) -> bool:
        cursor = db.execute(
            """INSERT INTO events (event_id, student_id, course_id, credits, payload)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT(event_id) DO NOTHING""",
            (event.event_id, event.student_id, event.course_id, event.credits, event.to_json()),
        )
        if cursor.rowcount:
            return True
        old = db.execute("SELECT payload FROM events WHERE event_id = ?", (event.event_id,)).fetchone()
        if old["payload"] != event.to_json():
            raise EventConflict(f"Mã thông báo {event.event_id} đã có nội dung khác")
        return False

    def save(self, event: RegistrationEvent) -> bool:
        with self.connection() as db:
            return self.insert(db, event)

    def get(self, event_id: str) -> RegistrationEvent:
        with self.connection() as db:
            row = db.execute("SELECT payload FROM events WHERE event_id = ?", (event_id,)).fetchone()
        if row is None:
            raise ValueError(f"Không tìm thấy thông báo {event_id}")
        return RegistrationEvent.from_json(row["payload"])

    def mark_confirmed(self, event_id: str) -> None:
        with self.connection() as db:
            db.execute("UPDATE events SET confirmed = 1 WHERE event_id = ?", (event_id,))

    def history(self) -> list[sqlite3.Row]:
        with self.connection() as db:
            return db.execute("SELECT * FROM events ORDER BY sequence").fetchall()
