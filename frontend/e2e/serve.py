"""Serve the built frontend and the normal API from a disposable loopback origin."""

import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep

from swarmlab.local_lab import local_server


def main(stop_file: Path) -> None:
    with (
        TemporaryDirectory(prefix="swarmlab-e2e-") as data,
        socket.socket() as listener,
    ):
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        frontend = Path(__file__).resolve().parents[1] / "dist"
        server = local_server(frontend, Path(data), port, log_level="warning")
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            startup_deadline = monotonic() + 15
            while not server.started:
                if not thread.is_alive() or monotonic() >= startup_deadline:
                    raise RuntimeError("The disposable backend did not start.")
                sleep(0.02)
            print(f"http://127.0.0.1:{port}", flush=True)
            deadline = monotonic() + 90
            while thread.is_alive() and not stop_file.exists():
                if monotonic() >= deadline:
                    raise TimeoutError("The browser test server exceeded its lifetime.")
                sleep(0.05)
        finally:
            server.should_exit = True
            thread.join(timeout=8)
            if thread.is_alive():
                raise RuntimeError("The disposable backend did not stop.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
