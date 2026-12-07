"""Tests that web_fetch reads a web page as text a citation can name.

Each test serves pages from a throwaway site on this machine, and runs the
tool as Azathoth runs it. The site is on a private address, so each test
allows private addresses but the one that shows they are refused.
"""

import hashlib
import re
import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from azathoth.citations import SegmentedText
from azathoth.tools import ToolExecutionError
from pydantic import JsonValue

from tests.harness import run

PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy")

PAGE = b"""<!doctype html>
<html>
<head>
  <title>  The Outer
  Gods </title>
  <style>body { color: black; }</style>
  <base href="/docs/">
</head>
<body>
  <nav><a href="/elsewhere">Skip this</a></nav>
  <h1>Azathoth</h1>
  <p>The   daemon sultan
  sits at the centre.<br>He is <a href="sultan#throne">blind</a> and idiot.</p>
  <script>alert("not text");</script>
  <ul><li>Nyarlathotep</li><li><a href="https://example.com/yog">Yog-Sothoth</a></li></ul>
  <pre>line one
  line two</pre>
  <a href="sultan">blind again</a>
  <a href="mailto:eris@example.com">write</a>
</body>
</html>
"""

BLOCKS = (
    "Azathoth",
    "The daemon sultan sits at the centre.\nHe is blind and idiot.",
    "Nyarlathotep",
    "Yog-Sothoth",
    "line one\n  line two",
    "blind again write",
)


@dataclass
class Site:
    """A site serving the pages it is given, and keeping every path asked for."""

    base: str
    pages: dict[str, tuple[int, dict[str, str], bytes]] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)

    def serve(
        self,
        path: str,
        body: bytes,
        media_type: str = "text/html; charset=utf-8",
        status: int = 200,
        **headers: str,
    ) -> str:
        """Serve a page at a path; return its URL."""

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
            status, headers, body = served.pages.get(
                self.path, (404, {"Content-Type": "text/plain"}, b"gone")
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


def fetch(
    url: str,
    **settings: JsonValue,
) -> dict[str, JsonValue]:
    """Run web_fetch on a URL, allowing private addresses unless told otherwise."""

    return run("web_fetch", {"url": url, "settings": {"allow_private": True, **settings}})


def blocks(
    read: dict[str, JsonValue],
) -> list[str]:
    """Return the text of each segment of a page that was read."""

    extraction = SegmentedText.model_validate(read["extraction"])

    return [extraction.text[each.start : each.end] for each in extraction.segments]


# A page


def test_an_html_page_is_read_as_its_blocks_in_segments_azathoth_keeps(
    site: Site,
) -> None:
    url = site.serve("/page", PAGE)

    read = fetch(url + "#top")
    extraction = SegmentedText.model_validate(read["extraction"])

    assert read["read"] is True
    assert (read["url"], read["final_url"], read["status"]) == (url, url, 200)
    assert read["title"] == "The Outer Gods"
    assert read["media_type"] == "text/html"
    assert read["digest"] == hashlib.sha256(PAGE).hexdigest()
    assert read["size_bytes"] == len(PAGE)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", str(read["fetched_at"]))
    assert blocks(read) == list(BLOCKS)
    assert extraction.text == "\n\n".join(BLOCKS)
    assert [each.id for each in extraction.segments] == [f"s{n}" for n in range(1, 7)]
    assert (extraction.tool, extraction.source_digest) == ("web_fetch", read["digest"])


def test_a_pages_links_are_resolved_listed_once_and_only_http(
    site: Site,
) -> None:
    read = fetch(site.serve("/page", PAGE))

    assert read["links"] == [
        {"url": f"{site.base}/docs/sultan", "text": "blind"},
        {"url": "https://example.com/yog", "text": "Yog-Sothoth"},
    ]


def test_links_beyond_the_most_asked_for_are_left_out(
    site: Site,
) -> None:
    read = fetch(site.serve("/page", PAGE), max_links=1)

    assert read["links"] == [{"url": f"{site.base}/docs/sultan", "text": "blind"}]


def test_a_text_page_is_divided_at_its_blank_lines(
    site: Site,
) -> None:
    body = b"First paragraph,\nstill first.\n\n\n  \nSecond.  \r\n\r\nThird.\n"

    read = fetch(site.serve("/notes.txt", body, "text/plain"))

    assert blocks(read) == ["First paragraph,\nstill first.", "Second.", "Third."]
    assert read["title"] is None
    assert read["links"] == []


@pytest.mark.parametrize(
    ("media_type", "body"),
    [
        ("text/html; charset=iso-8859-1", "<p>Café</p>".encode("latin-1")),
        ("text/html", '<meta charset="iso-8859-1"><p>Café</p>'.encode("latin-1")),
        ("text/html", "\ufeff<p>Cafe\u0301</p>".encode()),
    ],
)
def test_a_page_is_decoded_by_its_charset_and_put_in_nfc(
    site: Site,
    media_type: str,
    body: bytes,
) -> None:
    assert blocks(fetch(site.serve("/cafe", body, media_type))) == ["Café"]


# Redirects


def test_a_redirect_is_followed_and_the_page_it_reaches_named(
    site: Site,
) -> None:
    site.serve("/moved", b"", status=301, Location="/page")
    url = site.serve("/page", PAGE)

    read = fetch(f"{site.base}/moved")

    assert (read["url"], read["final_url"]) == (f"{site.base}/moved", url)


def test_more_redirects_than_allowed_leave_the_page_unread(
    site: Site,
) -> None:
    site.serve("/one", b"", status=302, Location="/two")
    site.serve("/two", b"", status=302, Location="/page")
    site.serve("/page", PAGE)

    read = fetch(f"{site.base}/one", max_redirects=1)

    assert read["read"] is False
    assert read["reason"] == (
        f"web_fetch followed 1 redirects from {site.base}/one without reaching a page."
    )


# Pages it does not read


def test_a_private_address_is_refused_unless_allowed(
    site: Site,
) -> None:
    url = site.serve("/page", PAGE)

    read = run("web_fetch", {"url": url})

    assert read["read"] is False
    assert read["reason"] == "web_fetch reads only public addresses; 127.0.0.1 is not one."
    assert site.asked == []


def test_a_name_resolving_to_a_private_address_is_refused(
    site: Site,
) -> None:
    port = site.base.rsplit(":", 1)[1]

    read = run("web_fetch", {"url": f"http://localhost:{port}/page"})

    assert read["read"] is False
    assert str(read["reason"]).startswith("web_fetch reads only public addresses; localhost is at")


def test_a_page_robots_txt_disallows_is_not_read(
    site: Site,
) -> None:
    site.serve("/robots.txt", b"User-agent: AzathothWebFetch\nDisallow: /private\n", "text/plain")
    site.serve("/private/page", PAGE)
    allowed = site.serve("/page", PAGE)

    refused = fetch(f"{site.base}/private/page")

    assert refused["reason"] == (
        f"web_fetch is not allowed to read {site.base}/private/page by its site's robots.txt."
    )
    assert fetch(allowed)["read"] is True
    assert fetch(f"{site.base}/private/page", respect_robots=False)["read"] is True
    assert site.asked == ["/robots.txt", "/robots.txt", "/page", "/private/page"]


def test_a_site_without_robots_txt_allows_everything(
    site: Site,
) -> None:
    assert fetch(site.serve("/page", PAGE))["read"] is True
    assert site.asked == ["/robots.txt", "/page"]


def test_a_site_whose_robots_txt_fails_allows_nothing(
    site: Site,
) -> None:
    site.serve("/robots.txt", b"down", "text/plain", status=503)

    read = fetch(site.serve("/page", PAGE))

    assert read["read"] is False
    assert site.asked == ["/robots.txt"]


def test_an_http_error_is_named_with_its_status(
    site: Site,
) -> None:
    read = fetch(f"{site.base}/missing")

    assert read == {
        "url": f"{site.base}/missing",
        "fetched_at": read["fetched_at"],
        "read": False,
        "reason": f"web_fetch got HTTP 404 Not Found from {site.base}/missing.",
        "status": 404,
    }


def test_a_page_larger_than_allowed_is_not_read(
    site: Site,
) -> None:
    url = site.serve("/page", PAGE)

    read = fetch(url, max_bytes=100)

    assert read["reason"] == f"web_fetch found {url} larger than its max_bytes of 100."
    assert read["status"] == 200


def test_a_page_that_is_not_text_is_not_read(
    site: Site,
) -> None:
    url = site.serve("/paper.pdf", b"%PDF-1.7", "application/pdf")

    read = fetch(url)

    assert read["reason"] == f"web_fetch reads text and HTML pages; {url} is application/pdf."


def test_a_site_that_cannot_be_reached_is_named() -> None:
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]

    read = fetch(f"http://127.0.0.1:{port}/page", respect_robots=False)

    assert read["read"] is False
    assert str(read["reason"]).startswith(f"web_fetch could not read http://127.0.0.1:{port}/page:")


# Its inputs


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({}, "web_fetch needs 'url' to be an http or https URL."),
        ({"url": "ftp://example.com/file"}, "web_fetch needs 'url' to be an http or https URL."),
        (
            {"url": "https://example.com", "settings": {"max_bytes": 0}},
            "web_fetch needs 'max_bytes' to be a whole number from 1 to 20971520.",
        ),
        (
            {"url": "https://example.com", "settings": {"timeout_seconds": 61}},
            "web_fetch needs 'timeout_seconds' to be more than 0 and at most 60.",
        ),
        (
            {"url": "https://example.com", "settings": {"allow_private": "yes"}},
            "web_fetch needs 'allow_private' to be true or false.",
        ),
    ],
)
def test_inputs_it_cannot_use_are_refused(
    inputs: dict[str, JsonValue],
    message: str,
) -> None:
    with pytest.raises(ToolExecutionError) as raised:
        run("web_fetch", inputs)

    assert str(raised.value).endswith(f"exited with status 2: {message}")
