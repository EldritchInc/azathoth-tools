"""Search the web, and return what was found, ranked.

The search is asked of a backend; Brave Search is the one there is. Its key
is read from BRAVE_SEARCH_API_KEY, sent only in the header Brave reads it
from, and never written anywhere: not to the tool's output, and not to its
errors. BRAVE_SEARCH_API_URL may name another endpoint, such as a proxy in
front of Brave; it must be https, or http on this machine, so the key never
leaves the machine unencrypted.

One search is one request, which Brave may charge for. A query may be
narrowed to one site and to how recent its pages are, and results are
asked for a page at a time. Each result is a web page Brave found, with its
rank, title, URL, snippet, and how old Brave says it is; titles and
snippets are plain text, without Brave's emphasis. Only http and https
results are kept.

The tool uses Python's standard library only. A problem with its inputs
exits with status 2, and every other failure, a missing key or an error
from Brave among them, with status 1; errors are written as UTF-8,
whatever the platform's encoding.
"""

import html
import http.client
import ipaddress
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Final
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

NAME: Final = "web_search"
VERSION: Final = "1.0.0"
BACKENDS: Final = ("brave",)
KEY_VARIABLE: Final = "BRAVE_SEARCH_API_KEY"
URL_VARIABLE: Final = "BRAVE_SEARCH_API_URL"
BRAVE_URL: Final = "https://api.search.brave.com/res/v1/web/search"
USER_AGENT: Final = f"AzathothWebSearch/{VERSION} (+https://github.com/EldritchInc/azathoth-tools)"

MAX_QUERY: Final = 400
DEFAULT_COUNT: Final = 10
MAX_COUNT: Final = 20
MAX_OFFSET: Final = 9
TIMEOUT_SECONDS: Final = 30.0
MAX_ANSWER_BYTES: Final = 5 * 1024 * 1024

FRESHNESS: Final = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}
DATES: Final = re.compile(r"^(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})$")
DOMAIN: Final = re.compile(
    r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z][A-Za-z0-9-]{0,62}$"
)
TAG: Final = re.compile(r"<[^>]*>")
SCHEMES: Final = ("http", "https")


class Failure(Exception):
    """A failure to report on stderr, with the status to exit with."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Plan:
    """One search, as the tool's inputs ask for it."""

    query: str
    count: int
    offset: int
    freshness: str | None


def is_whole(
    value: object,
) -> bool:
    """Return whether a JSON value is an integer, and not a boolean."""

    return isinstance(value, int) and not isinstance(value, bool)


def freshness(
    value: object,
) -> str | None:
    """Return how recent results must be, as Brave takes it."""

    if value is None:
        return None

    refused = Failure(
        2,
        "web_search needs 'freshness' to be day, week, month, year, or two dates as "
        "YYYY-MM-DD..YYYY-MM-DD, the first no later than the second.",
    )

    if not isinstance(value, str):
        raise refused

    if value in FRESHNESS:
        return FRESHNESS[value]

    match = DATES.match(value)

    if match is None:
        raise refused

    try:
        first, last = date.fromisoformat(match.group(1)), date.fromisoformat(match.group(2))
    except ValueError as error:
        raise refused from error

    if first > last:
        raise refused

    return f"{first.isoformat()}to{last.isoformat()}"


def parse(
    inputs: object,
) -> Plan:
    """Return the search the tool's inputs ask for."""

    query = inputs.get("query") if isinstance(inputs, dict) else None

    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY:
        raise Failure(2, f"web_search needs 'query' to be from 1 to {MAX_QUERY} characters.")

    settings = inputs.get("settings", {}) if isinstance(inputs, dict) else {}

    if not isinstance(settings, dict):
        raise Failure(2, "web_search needs 'settings' to be an object.")

    backend = settings.get("backend", BACKENDS[0])

    if backend not in BACKENDS:
        raise Failure(
            2, f"web_search searches with {', '.join(BACKENDS)}; it has no backend {backend!r}."
        )

    def whole(name: str, default: int, least: int, most: int) -> int:
        value = settings.get(name, default)

        if not is_whole(value) or not least <= value <= most:
            raise Failure(
                2, f"web_search needs '{name}' to be a whole number from {least} to {most}."
            )

        return int(value)

    site = settings.get("site")

    if site is not None and (not isinstance(site, str) or DOMAIN.match(site) is None):
        raise Failure(2, "web_search needs 'site' to be a domain, such as example.com.")

    return Plan(
        query=query.strip() if site is None else f"{query.strip()} site:{site}",
        count=whole("count", DEFAULT_COUNT, 1, MAX_COUNT),
        offset=whole("offset", 0, 0, MAX_OFFSET),
        freshness=freshness(settings.get("freshness")),
    )


def endpoint() -> str:
    """Return the endpoint to ask: Brave's, or the one named, if it keeps the key safe."""

    url = os.environ.get(URL_VARIABLE) or BRAVE_URL
    parts = urlsplit(url)

    if parts.scheme == "https" and parts.hostname:
        return url

    try:
        local = parts.scheme == "http" and ipaddress.ip_address(parts.hostname or "").is_loopback
    except ValueError:
        local = parts.scheme == "http" and parts.hostname == "localhost"

    if not local:
        raise Failure(1, f"{URL_VARIABLE} must be an https URL, or http on this machine.")

    return url


def plain(
    text: object,
) -> str:
    """Return a title or snippet as plain text: Brave's emphasis dropped, entities read."""

    return " ".join(html.unescape(TAG.sub("", text)).split()) if isinstance(text, str) else ""


def brave(
    plan: Plan,
) -> list[dict[str, object]]:
    """Ask Brave Search; return the web pages it found, ranked."""

    key = os.environ.get(KEY_VARIABLE)

    if not key:
        raise Failure(1, f"web_search needs {KEY_VARIABLE}, which is not set.")

    asked: dict[str, str | int] = {"q": plan.query, "count": plan.count}

    if plan.offset:
        asked["offset"] = plan.offset

    if plan.freshness is not None:
        asked["freshness"] = plan.freshness

    request = Request(
        f"{endpoint()}?{urlencode(asked)}",
        headers={
            "Accept": "application/json",
            "X-Subscription-Token": key,
            "User-Agent": USER_AGENT,
        },
    )

    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_ANSWER_BYTES + 1)
    except HTTPError as error:
        error.close()
        raise Failure(1, f"Brave Search answered HTTP {error.code} {error.reason}.") from None
    except (URLError, OSError, http.client.HTTPException) as error:
        reason = error.reason if isinstance(error, URLError) else error
        raise Failure(1, f"web_search could not reach Brave Search: {reason}.") from None

    if len(body) > MAX_ANSWER_BYTES:
        raise Failure(1, "Brave Search answered with more than web_search reads.")

    try:
        answer = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise Failure(1, "Brave Search answered with something that is not JSON.") from None

    web = answer.get("web") if isinstance(answer, dict) else None
    found = web.get("results", []) if isinstance(web, dict) else []
    results: list[dict[str, object]] = []

    for each in found if isinstance(found, list) else []:
        url = each.get("url") if isinstance(each, dict) else None

        if not isinstance(each, dict) or not isinstance(url, str):
            continue

        if urlsplit(url).scheme not in SCHEMES:
            continue

        age = each.get("age")
        published = each.get("page_age")
        results.append(
            {
                "rank": len(results) + 1,
                "title": plain(each.get("title")),
                "url": url,
                "snippet": plain(each.get("description")),
                "age": age if isinstance(age, str) and age else None,
                "published": published if isinstance(published, str) and published else None,
            }
        )

    return results


def main() -> None:
    """Search as the tool's inputs ask, and print what was found."""

    try:
        try:
            inputs = json.load(sys.stdin)
        except json.JSONDecodeError as error:
            raise Failure(2, f"web_search needs its inputs as a JSON object: {error}.") from error

        plan = parse(inputs)
        searched_at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        results = brave(plan)
    except Failure as failure:
        sys.stderr.buffer.write(failure.message.encode("utf-8"))
        sys.stderr.flush()
        sys.exit(failure.status)

    json.dump(
        {
            "query": plan.query,
            "backend": BACKENDS[0],
            "searched_at": searched_at,
            "results": results,
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()
