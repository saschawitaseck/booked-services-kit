import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NOW = "2026-12-18T10:00:00+01:00"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server_process():
    procs = []

    def start(*args: str) -> int:
        port = free_port()
        flag = args[0]
        p = subprocess.Popen(
            [sys.executable, "-m", "reference_server.server", flag, str(port), "--now", NOW, *args[1:]],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(p)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.1).close()
                return port
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("server did not start")

    yield start
    for p in procs:
        p.terminate()
        p.wait(timeout=5)
