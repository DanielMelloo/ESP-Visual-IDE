"""Desktop launcher for ESP Visual IDE (FastAPI local backend + PyWebView shell)."""

from __future__ import annotations

import argparse
import socket
import threading
import time
import urllib.request

import uvicorn

from esp_ide.api.app import create_app


def _find_free_port(preferred: int = 8765) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])


def _wait_for_server(url: str, timeout_s: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=0.5) as resp:
                if resp.status == 200:
                    return
        except Exception:  # noqa: BLE001
            time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description="ESP Visual IDE Desktop Launcher")
    parser.add_argument("--port", type=int, default=8765, help="Local API port (default: 8765)")
    parser.add_argument(
        "--web",
        action="store_true",
        help="Run only the local web server without opening the PyWebView desktop window.",
    )
    parser.add_argument(
        "--dev-url",
        type=str,
        default=None,
        help="Optional frontend dev server URL (e.g. http://localhost:5173) for PyWebView.",
    )
    args = parser.parse_args()

    port = args.port if args.web else _find_free_port(args.port)
    app = create_app()

    if args.web:
        print(f"ESP Visual IDE API/Web disponível em http://127.0.0.1:{port}")
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
        return

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    api_url = f"http://127.0.0.1:{port}"
    _wait_for_server(api_url)

    import webview  # Imported lazily so headless/test environments don't require GUI bindings

    window_url = args.dev_url or api_url
    webview.create_window(
        title="ESP Visual IDE",
        url=window_url,
        width=1440,
        height=900,
        min_size=(1080, 680),
        background_color="#0f141c",
    )
    try:
        webview.start(debug=bool(args.dev_url))
    finally:
        server.should_exit = True


if __name__ == "__main__":
    main()
