"""Program 1: publish registrations, list history, resend an old message."""

import argparse
import sqlite3
import sys

import pika

from enrollment.broker import publish
from enrollment.config import configure_console, data_dir
from enrollment.events import RegistrationEvent
from enrollment.storage import EventStore


def main() -> int:
    configure_console()
    parser = argparse.ArgumentParser(description="Đăng ký môn và gửi lại thông báo cũ")
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register", help="Tạo và gửi thông báo đăng ký")
    register.add_argument("student_id")
    register.add_argument("course_id")
    register.add_argument("credits", type=int)
    resend = commands.add_parser("resend", help="Gửi lại nguyên thông báo theo event_id")
    resend.add_argument("event_id")
    commands.add_parser("history", help="Xem lịch sử và trạng thái xác nhận")
    args = parser.parse_args()
    event = None
    try:
        store = EventStore(data_dir() / "registration.sqlite3")
        if args.command == "history":
            rows = store.history()
            if not rows:
                print("Chưa có thông báo.")
            for row in rows:
                status = "đã xác nhận" if row["confirmed"] else "chưa xác nhận"
                print(f"{row['event_id']} | {row['student_id']} | {row['course_id']} | "
                      f"{row['credits']} tín chỉ | {status}")
            return 0
        if args.command == "register":
            event = RegistrationEvent.create(args.student_id, args.course_id, args.credits)
            store.save(event)  # Keep the ID even when publishing fails.
        else:
            event = store.get(args.event_id)
        print(f"Mã thông báo: {event.event_id}", flush=True)
        publish(event)
        store.mark_confirmed(event.event_id)
        print(f"Đã gửi đăng ký: SV {event.student_id}, môn {event.course_id}, "
              f"{event.credits} tín chỉ.")
        return 0
    except (ValueError, OSError, sqlite3.Error, pika.exceptions.AMQPError) as exc:
        # Connection exceptions may contain credentials; only print their class.
        detail = type(exc).__name__ if isinstance(exc, pika.exceptions.AMQPError) else str(exc)
        print(f"Không thể hoàn tất: {detail}", file=sys.stderr)
        if event is not None:
            print(f"Gửi lại: python -m enrollment.registration resend {event.event_id}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
