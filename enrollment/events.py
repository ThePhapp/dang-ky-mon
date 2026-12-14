"""Validated, versioned JSON messages; the event ID survives retries."""

from dataclasses import asdict, dataclass
import json
from uuid import uuid4


@dataclass(frozen=True)
class RegistrationEvent:
    event_id: str
    student_id: str
    course_id: str
    credits: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        for name in ("event_id", "student_id", "course_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"{name} phải là chuỗi không rỗng, không có khoảng trắng ở hai đầu")
        if type(self.credits) is not int or not 1 <= self.credits <= 30:
            raise ValueError("credits phải là số nguyên từ 1 đến 30")
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("schema_version không được hỗ trợ")

    @classmethod
    def create(cls, student_id: str, course_id: str, credits: int) -> "RegistrationEvent":
        return cls(str(uuid4()), student_id, course_id, credits)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, body: bytes | str) -> "RegistrationEvent":
        try:
            value = json.loads(body)
            if not isinstance(value, dict):
                raise ValueError("Thông báo phải là JSON object")
            return cls(**value)
        except (TypeError, UnicodeError) as exc:
            raise ValueError("Thông báo không đúng định dạng") from exc
