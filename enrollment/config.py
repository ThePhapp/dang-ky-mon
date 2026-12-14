"""Local configuration shared by the four programs."""

import os
from pathlib import Path


def rabbitmq_url() -> str:
    return os.environ.get(
        "RABBITMQ_URL", "amqp://student:local-demo-only@localhost:5672/%2F"
    )


def data_dir() -> Path:
    path = Path(os.environ.get("DATA_DIR", "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path
