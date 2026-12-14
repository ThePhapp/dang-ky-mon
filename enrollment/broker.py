"""Durable fanout topology: every service owns a separate queue."""

import pika

from enrollment.config import rabbitmq_url
from enrollment.events import RegistrationEvent

EXCHANGE = "enrollment.registered"
DEAD_EXCHANGE = "enrollment.rejected"
DEAD_QUEUE = "enrollment.dead_letters"
QUEUES = {
    "email": "enrollment.email",
    "tuition": "enrollment.tuition",
    "timetable": "enrollment.timetable",
}


def connect() -> pika.BlockingConnection:
    params = pika.URLParameters(rabbitmq_url())
    params.heartbeat = 60
    params.socket_timeout = 5
    params.blocked_connection_timeout = 15
    return pika.BlockingConnection(params)


def declare_topology(channel) -> None:
    channel.exchange_declare(exchange=EXCHANGE, exchange_type="fanout", durable=True)
    channel.exchange_declare(exchange=DEAD_EXCHANGE, exchange_type="fanout", durable=True)
    channel.queue_declare(queue=DEAD_QUEUE, durable=True)
    channel.queue_bind(queue=DEAD_QUEUE, exchange=DEAD_EXCHANGE)
    # Declare all subscriptions before publishing, even if consumers are offline.
    for queue in QUEUES.values():
        channel.queue_declare(
            queue=queue, durable=True,
            arguments={"x-dead-letter-exchange": DEAD_EXCHANGE},
        )
        channel.queue_bind(queue=queue, exchange=EXCHANGE)


def publish(event: RegistrationEvent) -> None:
    connection = connect()
    try:
        channel = connection.channel()
        declare_topology(channel)
        channel.confirm_delivery()
        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key="",
            body=event.to_json().encode("utf-8"),
            mandatory=True,
            properties=pika.BasicProperties(
                content_type="application/json", content_encoding="utf-8",
                delivery_mode=2, message_id=event.event_id, type="registration.created",
            ),
        )
    finally:
        connection.close()
