"""Consumer runner with manual ACK after committing local processing."""

import argparse
import sqlite3
import sys

import pika

from enrollment.broker import QUEUES, connect, declare_topology
from enrollment.config import configure_console, data_dir
from enrollment.events import RegistrationEvent
from enrollment.services import RegistrationService
from enrollment.storage import EventStore


def positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("Giá trị phải là số nguyên dương")
    return number


def run(name: str) -> int:
    configure_console()
    parser = argparse.ArgumentParser(description=f"Dịch vụ {name}")
    parser.add_argument("--max-messages", type=positive_int, help="Dừng sau N lần nhận, dùng khi demo/test")
    if name == "tuition":
        parser.add_argument("--unit-price", type=positive_int, default=500_000, help="Đơn giá VND/tín chỉ")
    args = parser.parse_args()
    connection = None
    try:
        service = RegistrationService(
            name, EventStore(data_dir() / f"{name}.sqlite3"), getattr(args, "unit_price", 500_000)
        )
        connection = connect()
        channel = connection.channel()
        declare_topology(channel)
        channel.basic_qos(prefetch_count=1)
        received = 0

        def on_message(ch, method, properties, body):
            nonlocal received
            try:
                event = RegistrationEvent.from_json(body)
                result = service.handle(event)
            except ValueError as exc:
                print(f"[{name}] Từ chối thông báo: {exc}", file=sys.stderr, flush=True)
                ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
            else:
                # The transaction has committed. A redelivery will be deduplicated.
                print(result, flush=True)
                ch.basic_ack(delivery_tag=method.delivery_tag)
            # Other failures close the connection without ACK; RabbitMQ requeues.
            received += 1
            if args.max_messages and received >= args.max_messages:
                ch.stop_consuming()

        channel.basic_consume(queue=QUEUES[name], on_message_callback=on_message, auto_ack=False)
        print(f"[{name}] Đang chờ thông báo... (Ctrl+C để dừng)", flush=True)
        channel.start_consuming()
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, sqlite3.Error, pika.exceptions.AMQPError) as exc:
        print(f"[{name}] Không thể chạy: {type(exc).__name__}", file=sys.stderr)
        return 1
    finally:
        if connection is not None and connection.is_open:
            connection.close()
