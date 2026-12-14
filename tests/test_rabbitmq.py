"""Opt-in end-to-end tests against a real, isolated RabbitMQ virtual host."""

import base64
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from uuid import uuid4

import pika

from enrollment.broker import DEAD_QUEUE, EXCHANGE, QUEUES, connect, declare_topology
from enrollment.storage import EventStore

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("RUN_RABBITMQ_TESTS") == "1", "Set RUN_RABBITMQ_TESTS=1 for a real broker")
class RabbitMQTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_url = os.environ.get(
            "RABBITMQ_TEST_URL", "amqp://student:local-demo-only@localhost:5672/%2F"
        )
        parts = urlsplit(base_url)
        cls.vhost = "enrollment-test-" + uuid4().hex
        cls.amqp_url = urlunsplit(parts._replace(path="/" + quote(cls.vhost, safe="")))
        management = os.environ.get("RABBITMQ_MANAGEMENT_URL", "http://localhost:15672")
        cls.management_endpoint = management.rstrip("/") + "/api/vhosts/" + quote(cls.vhost, safe="")
        credentials = f"{unquote(parts.username or '')}:{unquote(parts.password or '')}"
        cls.auth = "Basic " + base64.b64encode(credentials.encode()).decode()
        cls.management_request("PUT")
        cls.addClassCleanup(cls.management_request, "DELETE")

    @classmethod
    def management_request(cls, method):
        request = Request(cls.management_endpoint, method=method, headers={"Authorization": cls.auth})
        with urlopen(request, timeout=10) as response:
            return response.status

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data_path = Path(temp.name)
        self.env = dict(os.environ, RABBITMQ_URL=self.amqp_url, DATA_DIR=temp.name, PYTHONUTF8="1")
        env_patch = patch.dict(os.environ, self.env)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        connection = connect()
        try:
            channel = connection.channel()
            declare_topology(channel)
            for queue in (*QUEUES.values(), DEAD_QUEUE):
                channel.queue_purge(queue)
        finally:
            connection.close()

    def cli(self, module, *args, env=None, success=True):
        result = subprocess.run(
            [sys.executable, "-m", "enrollment." + module, *args],
            cwd=ROOT, env=env or self.env, capture_output=True, encoding="utf-8", timeout=25,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def history(self, service="registration"):
        return EventStore(self.data_path / f"{service}.sqlite3").history()

    def test_offline_fanout_and_resend_after_restart(self):
        self.cli("registration", "register", "SV001", "CSDL", "3")
        self.cli("registration", "register", "SV001", "MMT", "2")
        self.cli("registration", "register", "SV002", "CTDL", "4")
        # Start all services after publishing: every queue must retain all messages.
        outputs = {name: self.cli(name, "--max-messages", "3").stdout for name in QUEUES}
        self.assertEqual(outputs["email"].count("Đã gửi email"), 3)
        self.assertIn("2.500.000 VND", outputs["tuition"])
        self.assertIn("2.000.000 VND", outputs["tuition"])
        self.assertIn("CSDL, MMT", outputs["timetable"])
        original = self.history()[0]
        for _ in range(2):
            self.cli("registration", "resend", original["event_id"])
            for name in QUEUES:
                self.assertIn("trùng", self.cli(name, "--max-messages", "1").stdout)
                self.assertEqual(len(self.history(name)), 3)
        self.assertEqual(len(self.history()), 3)

    def test_invalid_payload_goes_to_dead_letter_queue(self):
        connection = connect()
        try:
            channel = connection.channel()
            channel.confirm_delivery()
            channel.basic_publish(
                exchange=EXCHANGE, routing_key="", body=b'{"credits": -1}',
                properties=pika.BasicProperties(delivery_mode=2), mandatory=True,
            )
            for name in QUEUES:
                self.assertIn("Từ chối", self.cli(name, "--max-messages", "1").stderr)
                self.assertEqual(self.history(name), [])
            rejected = []
            deadline = time.monotonic() + 5
            while len(rejected) < 3 and time.monotonic() < deadline:
                method, _, body = channel.basic_get(DEAD_QUEUE, auto_ack=True)
                if method:
                    rejected.append(body)
                else:
                    connection.sleep(0.05)
            self.assertEqual(rejected, [b'{"credits": -1}'] * 3)
        finally:
            connection.close()

    def test_unacknowledged_delivery_is_requeued(self):
        self.cli("registration", "register", "SV001", "CSDL", "3")
        connection = connect()
        try:
            method, _, _ = connection.channel().basic_get(QUEUES["email"], auto_ack=False)
            self.assertIsNotNone(method)
            # Simulate a consumer disconnect before ACK.
        finally:
            connection.close()
        self.assertIn("Đã gửi email", self.cli("email", "--max-messages", "1").stdout)
        self.assertEqual(len(self.history("email")), 1)

    def test_publish_failure_keeps_original_event_for_retry(self):
        bad_parts = urlsplit(self.amqp_url)._replace(netloc="student:local-demo-only@127.0.0.1:1")
        bad_env = dict(self.env, RABBITMQ_URL=urlunsplit(bad_parts))
        self.cli("registration", "register", "SV001", "CSDL", "3", env=bad_env, success=False)
        event = self.history()[0]
        self.assertEqual(event["confirmed"], 0)
        self.cli("registration", "resend", event["event_id"])
        self.assertEqual(self.history()[0]["confirmed"], 1)
        self.assertIn("Đã gửi email", self.cli("email", "--max-messages", "1").stdout)
        self.assertEqual(self.history("email")[0]["event_id"], event["event_id"])
