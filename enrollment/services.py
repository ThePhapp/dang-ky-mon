"""Service behavior; each service has its own durable event ledger."""

from enrollment.events import RegistrationEvent
from enrollment.storage import EventStore


class RegistrationService:
    def __init__(self, name: str, store: EventStore, unit_price: int = 500_000):
        if name not in ("email", "tuition", "timetable"):
            raise ValueError("Dịch vụ không hợp lệ")
        if type(unit_price) is not int or unit_price <= 0:
            raise ValueError("Đơn giá phải là số nguyên dương (VND)")
        self.name = name
        self.store = store
        self.unit_price = unit_price

    def handle(self, event: RegistrationEvent) -> str:
        with self.store.connection() as db:
            if not self.store.insert(db, event):
                return f"[{self.name}] Bỏ qua thông báo trùng {event.event_id}"
            if self.name == "email":
                return (f"Đã gửi email cho SV {event.student_id}: đăng ký môn "
                        f"{event.course_id} ({event.credits} tín chỉ) [{event.event_id}]")
            if self.name == "tuition":
                credits = db.execute(
                    "SELECT SUM(credits) FROM events WHERE student_id = ?", (event.student_id,)
                ).fetchone()[0]
                amount = f"{credits * self.unit_price:,}".replace(",", ".")
                return f"SV {event.student_id}: {credits} tín chỉ, tổng học phí {amount} VND"
            courses = db.execute(
                "SELECT DISTINCT course_id FROM events WHERE student_id = ? ORDER BY course_id",
                (event.student_id,),
            ).fetchall()
            return f"SV {event.student_id}: danh sách môn: " + ", ".join(row[0] for row in courses)
