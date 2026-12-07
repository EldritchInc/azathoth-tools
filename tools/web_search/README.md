# web_search

Search the web, and return the pages found, ranked. A research workflow
asks it each round's queries, then reads what it found with
[`web_fetch`](../web_fetch/README.md).

It is an **official** tool. It asks a search engine, and declares `read`;
each search is a request the engine may charge for, so it declares `spend`
too. Its query leaves this machine for the engine, so it handles `public`
data only.

## What It Needs

Python 3.11 or later, as `python`, and nothing else: it uses the standard
library only. It searches with [Brave Search](https://brave.com/search/api/),
the one backend it has, with a key from Brave's API dashboard in
`BRAVE_SEARCH_API_KEY`. Brave's plans say what a search costs.

The key is read from the environment Azathoth runs in, sent only in the
header Brave reads it from, and never written anywhere: not to the tool's
output, and not to its errors, even when Brave's own error repeats it.

`BRAVE_SEARCH_API_URL` may name another endpoint, such as a proxy in front
of Brave. It must be an https URL, or http on this machine, so the key
never leaves the machine unencrypted.

It grants itself those two, the proxy variables (`HTTP_PROXY`,
`HTTPS_PROXY`, `NO_PROXY`, and their lowercase forms) and `SSL_CERT_FILE`
and `SSL_CERT_DIR`, and nothing else of Azathoth's.

## Inputs

```json
{
  "query": "Azathoth daemon sultan",
  "settings": {
    "backend": "brave",
    "count": 10,
    "offset": 0,
    "freshness": "month",
    "site": "en.wikipedia.org"
  }
}
```

- `query`: what to search for, from 1 to 400 characters.
- `settings`, each optional:
  - `backend`: the search engine; `brave`, the only one, by default.
  - `count`: how many results, from 1 to 20; 10 by default.
  - `offset`: which page of results, from 0 to 9, each `count` long; the
    first, 0, by default.
  - `freshness`: how recent the pages must be: `day`, `week`, `month`,
    `year`, or two dates as `2026-01-01..2026-06-30`. Any age by default.
  - `site`: one domain to search within, such as `example.com`.

## Outputs

```json
{
  "query": "Azathoth daemon sultan site:en.wikipedia.org",
  "backend": "brave",
  "searched_at": "2026-12-07T16:40:00Z",
  "results": [
    {
      "rank": 1,
      "title": "Azathoth - Wikipedia",
      "url": "https://en.wikipedia.org/wiki/Azathoth",
      "snippet": "Azathoth is a deity in the Cthulhu Mythos …",
      "age": "2 days ago",
      "published": "2026-12-05T10:00:00"
    }
  ]
}
```

- `query` is what was asked of the engine, `site` and all, and
  `searched_at` when, in UTC.
- `results` are the web pages the engine found, in its order, numbered
  from 1 by `rank`. Only http and https pages are kept.
- Each has its `title`, `url` and `snippet`, as plain text, without the
  engine's emphasis. `age` is how old the engine says the page is, in its
  own words, and `published` the date it gives the page; either is `null`
  when it gives none.

A missing key, an error from the engine, or an answer that is not what it
should be fails the step with status 1 and the reason, so a step's retry
policy can try again; a rate limit is `HTTP 429 Too Many Requests`.
Inputs it cannot use fail the step with status 2.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "web_search", "version": "1.0.0", "runtime": "process"}
  },
  "inputs": [
    {"name": "query", "source": {"name": "query"}},
    {"name": "settings", "source": {"value": {"count": 5, "freshness": "year"}}}
  ],
  "outputs": [
    {"name": "results", "path": ["results"]}
  ],
  "retry_policy": {
    "max_attempts": 3,
    "initial_delay_seconds": 2.0,
    "backoff_multiplier": 2.0,
    "maximum_delay_seconds": 30.0
  }
}
```

## Its Dependencies

None beyond Python's standard library. Brave Search is a service with its
own terms, which a key's holder agrees to.
