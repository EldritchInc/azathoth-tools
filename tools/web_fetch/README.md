# web_fetch

Read one web page as text, in segments a citation can name. A research
workflow reads each page a search found with it, and follows the links it
lists.

It is an **official** tool. It reads the web, and declares `read`. Whatever
it is given leaves this machine for the site it names, so it handles
`public` data only.

## What It Needs

Python 3.11 or later, as `python`, and nothing else: it uses the standard
library only. It grants itself the proxy variables (`HTTP_PROXY`,
`HTTPS_PROXY`, `NO_PROXY`, and their lowercase forms) and `SSL_CERT_FILE`
and `SSL_CERT_DIR`, and nothing else of Azathoth's.

## Inputs

```json
{
  "url": "https://en.wikipedia.org/wiki/Azathoth",
  "settings": {
    "max_bytes": 2097152,
    "timeout_seconds": 20,
    "max_redirects": 5,
    "max_links": 200,
    "allow_private": false,
    "respect_robots": true
  }
}
```

- `url`: the page, http or https. A fragment is dropped.
- `settings`, each optional:
  - `max_bytes`: the most it reads, from 1 to 20 MiB; 2 MiB by default.
    A larger page is not read.
  - `timeout_seconds`: how long each request may wait, at most 60; 20 by
    default. The whole tool may run for 120 seconds.
  - `max_redirects`: how many redirects it follows, from 0 to 10; 5 by
    default.
  - `max_links`: how many of the page's links it lists, from 0 to 1000;
    200 by default.
  - `allow_private`: whether it may read a host on a private, loopback or
    link-local address; `false` by default, so a link on a page cannot
    reach your network or a cloud's metadata service.
  - `respect_robots`: whether it honours each site's robots.txt; `true` by
    default.

Every URL on the way, the page's and each redirect's, is checked before it
is read: its scheme, its host's addresses, and its site's robots.txt. A
host's addresses are checked as it resolves them; the request then resolves
them again.

## Outputs

A page that was read:

```json
{
  "url": "https://en.wikipedia.org/wiki/Azathoth",
  "fetched_at": "2026-12-07T16:20:00Z",
  "read": true,
  "final_url": "https://en.wikipedia.org/wiki/Azathoth",
  "status": 200,
  "media_type": "text/html",
  "size_bytes": 184213,
  "digest": "<SHA-256 of the bytes read>",
  "title": "Azathoth - Wikipedia",
  "links": [{"url": "https://en.wikipedia.org/wiki/Nyarlathotep", "text": "Nyarlathotep"}],
  "extraction": {
    "tool": "web_fetch",
    "version": "1.0.0",
    "source_digest": "<SHA-256 of the bytes read>",
    "media_type": "text/html",
    "text": "Azathoth\n\nAzathoth is a deity in the Cthulhu Mythos …",
    "segments": [{"id": "s1", "start": 0, "end": 8}, {"id": "s2", "start": 10, "end": 52}]
  }
}
```

- `read` says whether the page was read; when it was not, `reason` says why.
- `url` is the URL asked for, `final_url` the one the page was read from,
  and `fetched_at` when the read began, in UTC.
- `digest` and `size_bytes` are the bytes read; `media_type` is what the
  site said they are, without its parameters. A page that names none is
  read as `text/plain`.
- `title` is an HTML page's title, or `null`.
- `links` are an HTML page's links, resolved against the page (and its
  `<base>`), http and https only, without fragments, each once, in the
  order the page gives them, with their text.
- `extraction` is the page's text as a segmented text, as Azathoth's
  document tools write one (ADR 0113). An HTML page's blocks, its
  paragraphs, headings, list items, table cells and the like, are one
  segment each, whitespace collapsed and line breaks kept; its head but
  its title, scripts, styles and navigation are left out. Any other text
  page is divided at its blank lines. Segments are `s1`, `s2` and on,
  joined by a blank line, and the text is in NFC.

A page that was not read, whatever the reason:

```json
{
  "url": "https://example.com/gone",
  "fetched_at": "2026-12-07T16:20:00Z",
  "read": false,
  "reason": "web_fetch got HTTP 404 Not Found from https://example.com/gone.",
  "status": 404
}
```

`status` is there when the site answered. A page is not read when its URL
is not http or https, its host is private and `allow_private` is not set,
its robots.txt disallows it, the site answers with an error, it is larger
than `max_bytes`, it is not text, it took too many redirects, or it cannot
be reached. A missing robots.txt, or one refused with a 4xx status, allows
everything; one that cannot be read allows nothing, as RFC 9309 says. So a
workflow reading many pages carries on past one that is gone.

Inputs it cannot use fail the step, with status 2 and the reason.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "web_fetch", "version": "1.0.0", "runtime": "process"}
  },
  "inputs": [
    {"name": "url", "source": {"name": "url"}},
    {"name": "settings", "source": {"value": {"max_bytes": 1048576}}}
  ],
  "outputs": [
    {"name": "page", "path": ["extraction"]},
    {"name": "links", "path": ["links"]}
  ]
}
```

## Its Dependencies

None beyond Python's standard library.
