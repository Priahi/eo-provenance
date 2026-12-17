"""Offline link checker: fixture maps and a local HTTP server."""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from eoprov.links import fetcher_from_map, urllib_fetcher, verify_links
from eoprov.register import load_register


class _Handler(BaseHTTPRequestHandler):
    def do_HEAD(self) -> None:
        if self.path == "/ok":
            self.send_response(200)
            self.end_headers()
            return
        if self.path == "/head-rejected":
            self.send_response(405)
            self.end_headers()
            return
        if self.path == "/slow":
            self._slow()
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path in {"/ok", "/head-rejected"}:
            body = b"x"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/slow":
            self._slow()
            return
        self.send_response(404)
        self.end_headers()

    def _slow(self) -> None:
        time.sleep(1.5)
        self.send_response(200)
        self.end_headers()

    def log_message(self, fmt: str, *args) -> None:
        return


def test_fixture_maps(fixtures) -> None:
    entries = load_register(fixtures / "register")
    passed = verify_links(entries, fetch=fetcher_from_map(json.loads((fixtures / "link_map_ok.json").read_text())))
    assert passed.ok
    assert passed.exit_code == 0
    assert passed.checked == 3
    assert {result.role for result in passed.results} == {"source_url", "licence_url", "weights_url"}

    failed = verify_links(
        entries,
        fetch=fetcher_from_map(json.loads((fixtures / "link_map_fail.json").read_text())),
    )
    assert not failed.ok
    assert failed.exit_code == 1
    weights = next(result for result in failed.results if result.role == "weights_url")
    assert weights.status == 404
    assert weights.ok is False


def test_map_miss_and_error_and_cache() -> None:
    entry = next(item for item in load_register() if item.id == "prithvi-eo-2.0")
    calls: list[str] = []

    def fetch(url: str, timeout: float) -> tuple[int | None, str | None]:
        del timeout
        calls.append(url)
        return 200, None

    report = verify_links([entry], fetch=fetch)
    assert report.ok
    assert report.checked == 3
    assert len(calls) == 2
    assert len(calls) == len(set(calls))

    missing = fetcher_from_map({})("https://example.com/absent", 1)
    assert missing == (None, "url not in offline map")
    errored = fetcher_from_map({"https://example.com/a": {"error": "timed out"}})(
        "https://example.com/a",
        1,
    )
    assert errored == (None, "timed out")


def test_urllib_fetcher_against_local_server() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    try:
        assert urllib_fetcher(f"{base}/ok", 2) == (200, None)
        assert urllib_fetcher(f"{base}/head-rejected", 2) == (200, None)
        status, error = urllib_fetcher(f"{base}/missing", 2)
        assert status == 404
        assert error == "HTTP 404"
        slow_status, slow_error = urllib_fetcher(f"{base}/slow", 0.2)
        assert slow_status is None
        assert slow_error
    finally:
        server.shutdown()
        server.server_close()

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed = sock.getsockname()[1]
    status, error = urllib_fetcher(f"http://127.0.0.1:{closed}", 1)
    assert status is None
    assert error
