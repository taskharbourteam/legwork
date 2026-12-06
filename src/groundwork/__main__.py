#!/usr/bin/env python
"""Entry point for the Groundwork application."""

import argparse
import logging
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

# Configure minimal logging early
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s:%(name)s:%(message)s",
                    datefmt="%H:%M:%S")
logging.getLogger("httpx").setLevel(logging.WARNING)   # the 30-second Ollama health poll is noise

# `kill -USR1 <pid>` writes every thread's stack to the log: how to see what a stuck server is doing.
import faulthandler  # noqa: E402
import signal  # noqa: E402

if hasattr(signal, "SIGUSR1"):
    faulthandler.register(signal.SIGUSR1, all_threads=True)

def _is_server_running(host: str, port: int, timeout: float = 1.0) -> bool:
    """Return True if a TCP connection to host:port can be made."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Groundwork app.")
    parser.add_argument("--port", type=int, default=8787, help="Port to listen on (default 8787)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser")
    parser.add_argument(
        "--data",
        type=Path,
        help="Path to the data directory (sets GROUNDWORK_DATA)",
    )
    args = parser.parse_args()

    if args.data:
        os.environ["GROUNDWORK_DATA"] = str(args.data)

    # Check if a server is already running
    host = "127.0.0.1"
    if _is_server_running(host, args.port):
        if not args.no_browser:
            webbrowser.open(f"http://{host}:{args.port}/")
        logging.info(
            f"Groundwork is already running at http://{host}:{args.port}/"
        )
        sys.exit(0)

    # Import after environment is configured
    from groundwork.api import create_app  # type: ignore

    app = create_app(background=True)   # background: the scheduled Gmail check

    if not args.no_browser:
        timer = threading.Timer(
            1.5, webbrowser.open, args=(f"http://{host}:{args.port}/",)
        )
        timer.start()

    import uvicorn

    uvicorn.run(app, host=host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
