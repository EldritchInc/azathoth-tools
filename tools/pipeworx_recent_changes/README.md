# pipeworx_recent_changes

Ask [Pipeworx](https://pipeworx.io) what changed for a US public company
since a date: its new SEC filings, and the news that mentions it. The answer
names which sources answered and which failed. A briefing workflow runs it
through [`segment_json`](../segment_json/README.md), so a cited step can
cite it.

It is an **official** tool, and a tool another server runs: Pipeworx serves
it, over MCP, and nothing of it runs on your machine. Review covered its
definition, as [TRUST.md](../../TRUST.md#a-tool-another-server-runs) says,
not Pipeworx's answers. It reads what Pipeworx answers, and declares `read`;
Pipeworx's plans count each call, so it declares `spend` too. What it is
given leaves this machine for Pipeworx, so it handles `public` data only.

## What It Needs

- Azathoth 1.7 or later with its MCP extra: `pip install "azathoth-ai[mcp]"`.
- A Pipeworx API key, in `PIPEWORX_API_KEY` in the environment Azathoth runs
  in. Azathoth reads it when each call is made, and sends it to Pipeworx as a
  bearer token, and nowhere else; it is never written to the definition, a
  step's output or evidence.

It calls `recent_changes` on Pipeworx's catalog pack,
`https://gateway.pipeworx.io/pipeworx-catalog/mcp`, within 60 seconds. The
gateway's root, `/mcp`, lists every tool Pipeworx serves, in one event larger
than Azathoth 1.7.2 reads, so the tool is pinned to the pack.

## Inputs

```json
{"type": "company", "value": "AAPL", "since": "30d"}
```

- `type`: `company`, the only kind Pipeworx answers today.
- `value`: a ticker or a zero-padded CIK.
- `since`: where the window starts: a date, such as `2026-11-01`, or a span
  back from today, such as `7d`, `30d`, `3m` or `1y`. A span moves with the
  day the step runs, so two runs a day apart ask about different windows;
  the answer's `since_date` says which.

## Outputs

Pipeworx answers in text, which is the step's output, as `text`: a JSON
object, shortened here from the call recorded in
`tests/fixtures/pipeworx/recent_changes.json`:

```json
{
  "resolved": true,
  "since": "30d",
  "since_date": "2026-11-09",
  "total_changes": 21,
  "company_name": "Apple Inc.",
  "sources_used": ["edgar", "bing_news", "patents"],
  "sources_failed": ["gdelt"],
  "news_fallback": "gdelt_unavailable",
  "new_filings": [{"form": "4", "date": "2026-12-03", "accession": "0001140361-26-046868", "_pipeworx_uri": "pipeworx://edgar/company/0000320193/filings/0001140361-26-046868"}],
  "recent_news": [{"title": "...", "url": "...", "publisher": "...", "seen_at": "20261209T062900Z", "source": "bing_news"}]
}
```

`segment_json` divides `text` given as `json_text`, so every field can be
cited by its path.

A filing is keyed by the company's CIK. A news item is a headline that
mentions the company, from whichever news source answered; a claim drawn
from one cites the headline, and says no more than the headline does.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "pipeworx_recent_changes", "version": "1.0.0", "runtime": "mcp"}
  },
  "inputs": [
    {"name": "type", "source": {"value": "company"}},
    {"name": "value", "source": {"name": "company"}},
    {"name": "since", "source": {"value": "30d"}}
  ],
  "outputs": [
    {"name": "changes_text", "path": ["text"]}
  ]
}
```

## When Pipeworx Changes It

The tool is pinned to the input schema Pipeworx listed for `recent_changes`,
and to its listing no output schema. If Pipeworx changes either, every step
calling the tool stops, naming both digests, rather than call it with
arguments it no longer takes. Write its document again with your key set,
read what changed, and review it:

```bash
azathoth tool from-mcp --tool recent_changes --url https://gateway.pipeworx.io/pipeworx-catalog/mcp --authorization PIPEWORX_API_KEY --timeout-seconds 60
```

## Its Dependencies

Azathoth's MCP extra. Pipeworx is a service with its own terms, which a key's
holder agrees to.
