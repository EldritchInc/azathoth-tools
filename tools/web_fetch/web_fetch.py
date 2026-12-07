"""Read one web page as text, in segments a citation can name.

The page is read with an HTTP(S) GET of at most max_bytes, each request
waiting at most timeout_seconds. Redirects are followed, at most
max_redirects of them, and every URL on the way is checked again before it
is read: it must be http or https, its host must resolve only to public
addresses unless allow_private is set, and its site's robots.txt must allow
it unless respect_robots is unset. A robots.txt that is missing, or refused
with any other 4xx status, allows everything; one that cannot be read
allows nothing, as RFC 9309 says.

A text/html page becomes text by its blocks: each paragraph, heading, list
item, table cell or other block is one segment, its whitespace collapsed,
its line breaks kept; scripts, styles, navigation and the document's head
are left out, but for its title. Any other text/* page is divided into
segments at its blank lines. Segments are named s1, s2, and so on, and
joined by a blank line. The text is in NFC. The page's links are listed,
resolved against the page, http and https only, without fragments, each
once.

Whatever the page says is returned as a segmented text, as Azathoth's
document tools write one (ADR 0113), with the digest of the bytes read. A
page that cannot be read, for whatever reason, is returned unread with the
reason, so a workflow reading many pages carries on past one that is gone.

The tool uses Python's standard library only. A problem with its inputs
exits with status 2; errors are written as UTF-8, whatever the platform's
encoding.
"""

import codecs
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import sys
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import Message
from html.parser import HTMLParser
from typing import Final
from urllib.error import HTTPError, URLError
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, OpenerDirector, Request, build_opener
from urllib.robotparser import RobotFileParser

NAME: Final = "web_fetch"
VERSION: Final = "1.0.0"
AGENT: Final = "AzathothWebFetch"
USER_AGENT: Final = f"{AGENT}/{VERSION} (+https://github.com/EldritchInc/azathoth-tools)"
ACCEPT: Final = "text/html, text/plain;q=0.9, text/*;q=0.8"

DEFAULT_MAX_BYTES: Final = 2 * 1024 * 1024
MAX_BYTES: Final = 20 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS: Final = 20.0
MAX_TIMEOUT_SECONDS: Final = 60.0
DEFAULT_MAX_REDIRECTS: Final = 5
MAX_REDIRECTS: Final = 10
DEFAULT_MAX_LINKS: Final = 200
MAX_LINKS: Final = 1000
ROBOTS_MAX_BYTES: Final = 500 * 1024
"""How much of a robots.txt is read, as RFC 9309 asks a crawler to parse at least."""

SCHEMES: Final = ("http", "https")
HTML: Final = "text/html"
TEXT_PREFIX: Final = "text/"
MEDIA_TYPE_PATTERN: Final = re.compile(r"^[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*$")
META_CHARSET: Final = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.I)
BLANK_LINES: Final = re.compile(r"\n[ \t]*\n")

SKIPPED: Final = frozenset(
    {"head", "script", "style", "noscript", "template", "svg", "math", "iframe", "nav"}
)
"""Elements whose text is not the page's, left out with everything inside them."""

BLOCKS: Final = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "body",
        "caption",
        "dd",
        "details",
        "dialog",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)
"""Elements that begin and end a segment."""


class Failure(Exception):
    """A problem with the tool's inputs, to report on stderr with the status to exit with."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Unreadable(Exception):
    """Why a page could not be read, with the HTTP status it answered with, if any."""

    def __init__(
        self,
        reason: str,
        status: int | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = sentence(reason)
        self.status = status


@dataclass(frozen=True)
class Plan:
    """One fetch, as the tool's inputs ask for it."""

    url: str
    max_bytes: int
    timeout_seconds: float
    max_redirects: int
    max_links: int
    allow_private: bool
    respect_robots: bool


@dataclass(frozen=True)
class Response:
    """A page as it was read: where from, its status, its headers and its bytes."""

    url: str
    status: int
    headers: Message
    body: bytes


class NoRedirects(HTTPRedirectHandler):
    """Leave every redirect to the tool, which checks each URL before it follows it."""

    def redirect_request(
        self,
        req: Request,
        fp: object,
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> None:
        return None


OPENER: Final[OpenerDirector] = build_opener(NoRedirects)

ROBOTS: dict[str, RobotFileParser | None] = {}
"""Each site's robots.txt this run read, or None where it allows nothing."""


def sentence(
    text: str,
) -> str:
    """Return text ending with exactly one period."""

    return text.rstrip().rstrip(".") + "."


def is_whole(
    value: object,
) -> bool:
    """Return whether a JSON value is an integer, and not a boolean."""

    return isinstance(value, int) and not isinstance(value, bool)


def parse(
    inputs: object,
) -> Plan:
    """Return the fetch the tool's inputs ask for."""

    if not isinstance(inputs, dict):
        raise Failure(2, "web_fetch needs 'url' to be an http or https URL.")

    url = inputs.get("url")
    parts = urlsplit(url) if isinstance(url, str) else None

    if parts is None or parts.scheme not in SCHEMES or not parts.hostname:
        raise Failure(2, "web_fetch needs 'url' to be an http or https URL.")

    settings = inputs.get("settings", {})

    if not isinstance(settings, dict):
        raise Failure(2, "web_fetch needs 'settings' to be an object.")

    def whole(name: str, default: int, least: int, most: int) -> int:
        value = settings.get(name, default)

        if not is_whole(value) or not least <= value <= most:
            raise Failure(
                2, f"web_fetch needs '{name}' to be a whole number from {least} to {most}."
            )

        return int(value)

    def flag(name: str, default: bool) -> bool:
        value = settings.get(name, default)

        if not isinstance(value, bool):
            raise Failure(2, f"web_fetch needs '{name}' to be true or false.")

        return value

    timeout = settings.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)

    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int | float)
        or not 0 < timeout <= MAX_TIMEOUT_SECONDS
    ):
        raise Failure(
            2,
            "web_fetch needs 'timeout_seconds' to be more than 0 and at most "
            f"{MAX_TIMEOUT_SECONDS:g}.",
        )

    return Plan(
        url=urldefrag(url)[0] if isinstance(url, str) else "",
        max_bytes=whole("max_bytes", DEFAULT_MAX_BYTES, 1, MAX_BYTES),
        timeout_seconds=float(timeout),
        max_redirects=whole("max_redirects", DEFAULT_MAX_REDIRECTS, 0, MAX_REDIRECTS),
        max_links=whole("max_links", DEFAULT_MAX_LINKS, 0, MAX_LINKS),
        allow_private=flag("allow_private", False),
        respect_robots=flag("respect_robots", True),
    )


def refusal(
    url: str,
    plan: Plan,
) -> str | None:
    """Return why a URL may not be read, or None when it may."""

    parts = urlsplit(url)

    try:
        port = parts.port
    except ValueError:
        return f"web_fetch cannot read {url}, whose port is not a number"

    if parts.scheme not in SCHEMES or not parts.hostname:
        return f"web_fetch reads only http and https URLs; {url} is not one"

    if plan.allow_private:
        return None

    host = parts.hostname

    try:
        found = socket.getaddrinfo(
            host, port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
    except (socket.gaierror, UnicodeError) as error:
        return f"web_fetch could not find {host}: {error}"

    for *_, address in found:
        ip = ipaddress.ip_address(str(address[0]).split("%", 1)[0])

        if not ip.is_global or ip.is_multicast:
            named = "" if host == str(ip) else f" is at {ip}, which"

            return f"web_fetch reads only public addresses; {host}{named} is not one"

    return None


def robots_allow(
    url: str,
    plan: Plan,
) -> bool:
    """Return whether the robots.txt of a URL's site allows this tool to read it."""

    parts = urlsplit(url)
    site = f"{parts.scheme}://{parts.netloc}"

    if site not in ROBOTS:
        try:
            response = get(f"{site}/robots.txt", plan, robots=False, limit=ROBOTS_MAX_BYTES)
        except Unreadable as unreadable:
            missing = unreadable.status is not None and 400 <= unreadable.status < 500
            parser = RobotFileParser()
            parser.parse([] if missing else ["User-agent: *", "Disallow: /"])
            ROBOTS[site] = parser
        else:
            parser = RobotFileParser()
            parser.parse(response.body.decode("utf-8", errors="replace").splitlines())
            ROBOTS[site] = parser

    found = ROBOTS[site]

    return found is not None and found.can_fetch(AGENT, url)


def get(
    url: str,
    plan: Plan,
    *,
    robots: bool,
    limit: int | None = None,
) -> Response:
    """Read a URL, following redirects and checking each URL on the way.

    With a limit, at most that many bytes are read and the rest dropped;
    without one, a page larger than max_bytes is unreadable.
    """

    current = url

    for _ in range(plan.max_redirects + 1):
        refused = refusal(current, plan)

        if refused is not None:
            raise Unreadable(refused)

        if robots and not robots_allow(current, plan):
            raise Unreadable(f"web_fetch is not allowed to read {current} by its site's robots.txt")

        request = Request(current, headers={"User-Agent": USER_AGENT, "Accept": ACCEPT})

        try:
            response = OPENER.open(request, timeout=plan.timeout_seconds)
        except HTTPError as error:
            location = error.headers.get("Location") if error.headers is not None else None
            error.close()

            if 300 <= error.code < 400 and location:
                current = urldefrag(urljoin(current, location))[0]
                continue

            raise Unreadable(
                f"web_fetch got HTTP {error.code} {error.reason} from {current}", error.code
            ) from error
        except (URLError, OSError, http.client.HTTPException, ValueError) as error:
            reason = error.reason if isinstance(error, URLError) else error
            raise Unreadable(f"web_fetch could not read {current}: {reason}") from error

        with response:
            cap = limit if limit is not None else plan.max_bytes

            try:
                body = response.read(cap + 1)
            except (OSError, http.client.HTTPException) as error:
                raise Unreadable(f"web_fetch could not read {current}: {error}") from error

            if len(body) > cap and limit is None:
                raise Unreadable(
                    f"web_fetch found {current} larger than its max_bytes of {cap}",
                    response.status,
                )

            return Response(
                url=current, status=response.status, headers=response.headers, body=body[:cap]
            )

    raise Unreadable(
        f"web_fetch followed {plan.max_redirects} redirects from {url} without reaching a page"
    )


def decoded(
    response: Response,
    media_type: str,
) -> str:
    """Return a page's text: by its declared charset, else an HTML page's meta, else UTF-8."""

    charset = response.headers.get_content_charset()

    if charset is None and media_type == HTML:
        match = META_CHARSET.search(response.body[:4096])
        charset = match.group(1).decode("ascii") if match else None

    try:
        codecs.lookup(charset or "utf-8")
    except LookupError:
        charset = None

    text = response.body.decode(charset or "utf-8", errors="replace")

    return unicodedata.normalize("NFC", text.removeprefix("﻿").replace("\r\n", "\n"))


def collapsed(
    text: str,
) -> str:
    """Return text with its whitespace collapsed, each line kept."""

    lines = (" ".join(line.split()) for line in text.split("\n"))

    return "\n".join(line for line in lines if line)


class Blocks(HTMLParser):
    """Divide an HTML page into its blocks of text, its title and its links."""

    def __init__(
        self,
        url: str,
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.base = url
        self.blocks: list[str] = []
        self.title: str | None = None
        self.links: list[dict[str, str]] = []
        self._seen: set[str] = set()
        self._buffer: list[str] = []
        self._skipping = 0
        self._preformatted = 0
        self._in_title = False
        self._title: list[str] = []
        self._anchors: list[tuple[str | None, list[str]]] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        named = dict(attrs)

        if tag == "title":
            self._in_title = True
        elif tag == "base" and named.get("href"):
            self.base = urljoin(self.base, named["href"] or "")
        elif tag in SKIPPED:
            self._skipping += 1
        elif self._skipping:
            return
        elif tag in BLOCKS:
            self.flush()
            self._preformatted += tag == "pre"
        elif tag == "br":
            self._buffer.append("\n")
        elif tag == "a":
            self._anchors.append((named.get("href"), []))

    def handle_endtag(
        self,
        tag: str,
    ) -> None:
        if tag == "title":
            self._in_title = False
            self.title = self.title or " ".join("".join(self._title).split()) or None
        elif tag in SKIPPED:
            self._skipping = max(self._skipping - 1, 0)
        elif self._skipping:
            return
        elif tag in BLOCKS:
            self.flush()
            self._preformatted -= tag == "pre" and self._preformatted > 0
        elif tag == "a" and self._anchors:
            href, text = self._anchors.pop()
            self.link(href, " ".join("".join(text).split()))

    def handle_data(
        self,
        data: str,
    ) -> None:
        if self._in_title:
            self._title.append(data)

        if self._skipping:
            return

        self._buffer.append(data if self._preformatted else data.replace("\n", " "))

        for _, text in self._anchors:
            text.append(data)

    def link(
        self,
        href: str | None,
        text: str,
    ) -> None:
        """List a link once, resolved against the page, if it is http or https."""

        if not href:
            return

        url = urldefrag(urljoin(self.base, href.strip()))[0]

        if urlsplit(url).scheme in SCHEMES and url not in self._seen:
            self._seen.add(url)
            self.links.append({"url": url, "text": text})

    def flush(
        self,
    ) -> None:
        """End the block under way, keeping it if it has text."""

        text = "".join(self._buffer)
        self._buffer = []

        if self._preformatted:
            lines = [line.rstrip() for line in text.split("\n")]
            block = "\n".join(lines).strip("\n")
        else:
            block = collapsed(text)

        if block.strip():
            self.blocks.append(block)

    def close(
        self,
    ) -> None:
        super().close()
        self.flush()

        while self._anchors:
            href, text = self._anchors.pop()
            self.link(href, " ".join("".join(text).split()))


def segmented(
    blocks: list[str],
    digest: str,
    media_type: str,
) -> dict[str, object]:
    """Return blocks of text as a segmented text: joined by blank lines, one segment each."""

    segments = []
    position = 0

    for number, block in enumerate(blocks, start=1):
        start = position + (2 if number > 1 else 0)
        segments.append({"id": f"s{number}", "start": start, "end": start + len(block)})
        position = start + len(block)

    return {
        "tool": NAME,
        "version": VERSION,
        "source_digest": digest,
        "media_type": media_type,
        "text": "\n\n".join(blocks),
        "segments": segments,
    }


def fetch(
    plan: Plan,
) -> dict[str, object]:
    """Read the page a plan names; return it as the tool's output, read or not."""

    fetched_at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    unread: dict[str, object] = {"url": plan.url, "fetched_at": fetched_at, "read": False}

    try:
        response = get(plan.url, plan, robots=plan.respect_robots)
    except Unreadable as unreadable:
        status = {} if unreadable.status is None else {"status": unreadable.status}

        return {**unread, "reason": unreadable.reason, **status}

    media_type = response.headers.get_content_type()

    if not media_type.startswith(TEXT_PREFIX) or MEDIA_TYPE_PATTERN.match(media_type) is None:
        return {
            **unread,
            "reason": f"web_fetch reads text and HTML pages; {response.url} is {media_type}.",
            "status": response.status,
        }

    digest = hashlib.sha256(response.body).hexdigest()
    text = decoded(response, media_type)
    title: str | None = None
    links: list[dict[str, str]] = []

    if media_type == HTML:
        parser = Blocks(response.url)
        parser.feed(text)
        parser.close()
        blocks = [unicodedata.normalize("NFC", block) for block in parser.blocks]
        title = parser.title
        links = parser.links[: plan.max_links]
    else:
        blocks = [
            block.strip("\n")
            for block in BLANK_LINES.split("\n".join(line.rstrip() for line in text.split("\n")))
            if block.strip()
        ]

    return {
        "url": plan.url,
        "fetched_at": fetched_at,
        "read": True,
        "final_url": response.url,
        "status": response.status,
        "media_type": media_type,
        "size_bytes": len(response.body),
        "digest": digest,
        "title": title,
        "links": links,
        "extraction": segmented(blocks, digest, media_type),
    }


def main() -> None:
    """Read the page the tool's inputs name, and print it."""

    try:
        try:
            inputs = json.load(sys.stdin)
        except json.JSONDecodeError as error:
            raise Failure(2, f"web_fetch needs its inputs as a JSON object: {error}.") from error

        plan = parse(inputs)
    except Failure as failure:
        sys.stderr.buffer.write(failure.message.encode("utf-8"))
        sys.stderr.flush()
        sys.exit(failure.status)

    json.dump(fetch(plan), sys.stdout)


if __name__ == "__main__":
    main()
