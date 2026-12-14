"""Local configuration shared by the four programs."""

import os
from pathlib import Path
import sys


def configure_console() -> None:
    # Windows redirected streams can default to cp1252, which cannot print Vietnamese.
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")


def rabbitmq_url() -> str:
    return os.environ.get(
        "RABBITMQ_URL", "amqp://student:local-demo-only@localhost:5672/%2F"
    )


def data_dir() -> Path:
    path = Path(os.environ.get("DATA_DIR", "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path
