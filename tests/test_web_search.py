"""Tests that web_search asks a search engine and returns what it found, ranked.

Each test stands a throwaway site in for Brave Search, named by
BRAVE_SEARCH_API_URL, and runs the tool as Azathoth runs it, so every
request the tool makes is kept, with its headers, for the test to read.
The key is a made-up one, and no test shows it anywhere but in the header
Brave reads it from.
"""

import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from azathoth.tools import ToolExecutionError
from pydantic import JsonValue

from tests.conftest import Site
from tests.harness import run

KEY = "made-up-brave-key-0412"

ANSWER = {
    "type": "search",
    "web": {
        "results": [
            {
                "title": "Azathoth - <strong>Wikipedia</strong>",
                "url": "https://en.wikipedia.org/wiki/Azathoth",
                "description": "<strong>Azathoth</strong> is a deity &amp; daemon sultan.",
                "age": "2 days ago",
                "page_age": "2026-12-05T10:00:00",
            },
            {
                "title": "The Outer Gods",
                "url": "https://example.com/outer",
                "description": "",
            },
            {"title": "Not the web", "url": "ftp://example.com/file", "description": "x"},
        ]
    },
}


@pytest.fixture
def brave(
    site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> Site:
    """Stand the throwaway site in for Brave Search, answering as it does, with the key set."""

    site.serve("/search", json.dumps(ANSWER).encode(), "application/json")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", KEY)
    monkeypatch.setenv("BRAVE_SEARCH_API_URL", f"{site.base}/search")

    return site


def asked(
    site: Site,
) -> dict[str, list[str]]:
    """Return the query the tool's one request asked."""

    (request,) = site.asked

    return parse_qs(urlsplit(request).query)


def fails(
    inputs: dict[str, JsonValue],
) -> str:
    """Return why the tool failed, as Azathoth reports it."""

    with pytest.raises(ToolExecutionError) as raised:
        run("web_search", inputs)

    return str(raised.value)


# A search


def test_a_search_returns_its_web_results_ranked_and_plain(
    brave: Site,
) -> None:
    found = run("web_search", {"query": "Azathoth"})

    assert found["query"] == "Azathoth"
    assert found["backend"] == "brave"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", str(found["searched_at"]))
    assert found["results"] == [
        {
            "rank": 1,
            "title": "Azathoth - Wikipedia",
            "url": "https://en.wikipedia.org/wiki/Azathoth",
            "snippet": "Azathoth is a deity & daemon sultan.",
            "age": "2 days ago",
            "published": "2026-12-05T10:00:00",
        },
        {
            "rank": 2,
            "title": "The Outer Gods",
            "url": "https://example.com/outer",
            "snippet": "",
            "age": None,
            "published": None,
        },
    ]


def test_it_asks_brave_with_its_key_for_the_results_asked_for(
    brave: Site,
) -> None:
    run(
        "web_search",
        {
            "query": "daemon sultan",
            "settings": {"count": 5, "offset": 2, "freshness": "week", "site": "example.com"},
        },
    )

    assert asked(brave) == {
        "q": ["daemon sultan site:example.com"],
        "count": ["5"],
        "offset": ["2"],
        "freshness": ["pw"],
    }
    assert brave.headers[0]["X-Subscription-Token"] == KEY
    assert brave.headers[0]["Accept"] == "application/json"


def test_a_dated_freshness_is_asked_as_brave_takes_it(
    brave: Site,
) -> None:
    run("web_search", {"query": "Azathoth", "settings": {"freshness": "2026-01-01..2026-06-30"}})

    assert asked(brave)["freshness"] == ["2026-01-01to2026-06-30"]


def test_by_default_it_asks_for_ten_results_from_the_first(
    brave: Site,
) -> None:
    run("web_search", {"query": "Azathoth"})

    assert asked(brave) == {"q": ["Azathoth"], "count": ["10"]}


def test_an_answer_without_web_results_finds_nothing(
    brave: Site,
) -> None:
    brave.serve("/search", b'{"type": "search"}', "application/json")

    assert run("web_search", {"query": "Azathoth"})["results"] == []


# When it cannot search


def test_without_its_key_it_fails_and_says_which_it_needs(
    brave: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY")

    assert fails({"query": "Azathoth"}).endswith(
        "exited with status 1: web_search needs BRAVE_SEARCH_API_KEY, which is not set."
    )
    assert brave.asked == []


@pytest.mark.parametrize(
    ("status", "reason"),
    [(401, "Unauthorized"), (429, "Too Many Requests"), (500, "Internal Server Error")],
)
def test_an_error_from_brave_fails_and_never_shows_the_key(
    brave: Site,
    status: int,
    reason: str,
) -> None:
    brave.serve(
        "/search", json.dumps({"error": {"detail": KEY}}).encode(), "application/json", status
    )

    failed = fails({"query": "Azathoth"})

    assert failed.endswith(f"exited with status 1: Brave Search answered HTTP {status} {reason}.")
    assert KEY not in failed


def test_an_answer_that_is_not_json_fails(
    brave: Site,
) -> None:
    brave.serve("/search", b"<html>", "text/html")

    assert fails({"query": "Azathoth"}).endswith(
        "exited with status 1: Brave Search answered with something that is not JSON."
    )


def test_an_endpoint_that_could_carry_the_key_off_this_machine_unencrypted_is_refused(
    brave: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BRAVE_SEARCH_API_URL", "http://search.example.com/search")

    assert fails({"query": "Azathoth"}).endswith(
        "exited with status 1: BRAVE_SEARCH_API_URL must be an https URL, or http on this machine."
    )


# Its inputs


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({}, "web_search needs 'query' to be from 1 to 400 characters."),
        ({"query": " "}, "web_search needs 'query' to be from 1 to 400 characters."),
        ({"query": "x" * 401}, "web_search needs 'query' to be from 1 to 400 characters."),
        (
            {"query": "x", "settings": {"backend": "google"}},
            "web_search searches with brave; it has no backend 'google'.",
        ),
        (
            {"query": "x", "settings": {"count": 21}},
            "web_search needs 'count' to be a whole number from 1 to 20.",
        ),
        (
            {"query": "x", "settings": {"offset": 10}},
            "web_search needs 'offset' to be a whole number from 0 to 9.",
        ),
        (
            {"query": "x", "settings": {"freshness": "fortnight"}},
            "web_search needs 'freshness' to be day, week, month, year, or two dates as "
            "YYYY-MM-DD..YYYY-MM-DD, the first no later than the second.",
        ),
        (
            {"query": "x", "settings": {"freshness": "2026-06-30..2026-01-01"}},
            "web_search needs 'freshness' to be day, week, month, year, or two dates as "
            "YYYY-MM-DD..YYYY-MM-DD, the first no later than the second.",
        ),
        (
            {"query": "x", "settings": {"site": "https://example.com/"}},
            "web_search needs 'site' to be a domain, such as example.com.",
        ),
    ],
)
def test_inputs_it_cannot_use_are_refused(
    brave: Site,
    inputs: dict[str, JsonValue],
    message: str,
) -> None:
    assert fails(inputs).endswith(f"exited with status 2: {message}")
    assert brave.asked == []
