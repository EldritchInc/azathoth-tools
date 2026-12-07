"""What the tools' tests share: a throwaway site on this machine, reached directly.

A tool reading the web is tested against pages this machine serves, so no
test reaches the internet, and every request a tool makes is kept, with its
headers, for the test to read.
"""

import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest

PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy")


@dataclass
class Site:
    """A site serving the pages it is given, and keeping every request made of it."""

    base: str
    pages: dict[str, tuple[int, dict[str, str], bytes]] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)
    headers: list[dict[str, str]] = field(default_factory=list)

    def serve(
        self,
        path: str,
        body: bytes,
        media_type: str = "text/html; charset=utf-8",
        status: int = 200,
        **headers: str,
    ) -> str:
        """Serve a page at a path, whatever query asks for it; return its URL."""

        self.pages[path] = (status, {"Content-Type": media_type, **headers}, body)

        return self.base + path


@pytest.fixture(autouse=True)
def no_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reach the throwaway site directly, whatever proxy this machine names."""

    for name in PROXIES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def site() -> Iterator[Site]:
    """Serve a throwaway site on this machine for one test."""

    served = Site(base="")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            served.asked.append(self.path)
            served.headers.append(dict(self.headers.items()))
            status, headers, body = served.pages.get(
                urlsplit(self.path).path, (404, {"Content-Type": "text/plain"}, b"gone")
            )
            self.send_response(status)

            for name, value in headers.items():
                self.send_header(name, value)

            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    served.base = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    yield served

    server.shutdown()
    server.server_close()
