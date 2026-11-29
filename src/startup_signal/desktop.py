"""Desktop entry point: private local server shown in a native window."""
import argparse
import os
import socket
import threading
import time

import uvicorn

from .config import builtin_database_url


def start_server() -> tuple[uvicorn.Server, str]:
    """Serve on a random loopback port in a background thread."""
    from .api import app

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_config=None))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            return server, f"http://127.0.0.1:{sock.getsockname()[1]}"
        if not thread.is_alive():
            break
        time.sleep(0.05)
    raise RuntimeError("The local engine did not start.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="startup-signal-terminal")
    parser.add_argument("--smoke-test", action="store_true", help="start, check and exit")
    args = parser.parse_args()

    # The desktop app ignores .env and DATABASE_URL meant for development.
    os.environ["DATABASE_URL"] = os.environ.get("SST_DATABASE_URL") or builtin_database_url()
    from .db import upgrade_database
    upgrade_database(os.environ["DATABASE_URL"])
    server, url = start_server()

    if args.smoke_test:
        import httpx
        httpx.get(f"{url}/api/overview").raise_for_status()
        assert "Startup Signal Terminal" in httpx.get(url).text, "interface files missing"
        print("smoke test passed")
    else:
        import webview
        webview.create_window("Startup Signal Terminal", url, width=1440, height=900,
                              min_size=(960, 640), background_color="#000000")
        webview.start()
    server.should_exit = True


if __name__ == "__main__":
    main()
