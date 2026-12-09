# pipeworx_entity_profile

Ask [Pipeworx](https://pipeworx.io) for a profile of a company, gathered
from several public sources at once: its recent SEC filings, its latest
annual fundamentals, its LEI, and what Pipeworx finds of its patents,
federal contracts, H-1B filings and news. The answer names which sources
answered, failed or were skipped. A briefing workflow runs it through
[`segment_json`](../segment_json/README.md), so a cited step can cite it.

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

It calls `entity_profile` on Pipeworx's catalog pack,
`https://gateway.pipeworx.io/pipeworx-catalog/mcp`, within 60 seconds. The
gateway's root, `/mcp`, lists every tool Pipeworx serves, in one event larger
than Azathoth 1.7.2 reads, so the tool is pinned to the pack.

## Inputs

```json
{"type": "company", "value": "AAPL"}
```

- `type`: `company` or `ticker`; Pipeworx treats them alike.
- `value`: a ticker, a zero-padded CIK, or a company's name. A name is looked
  up in SEC EDGAR and in national business registers.
- `country`, optional: the ISO 3166-1 code of the register a name should be
  looked up in, such as `GB`. It matters only for a name.

## Outputs

Pipeworx answers in text, which is the step's output, as `text`: a JSON
object, shortened here from the call recorded in
`tests/fixtures/pipeworx/entity_profile.json`:

```json
{
  "resolved": true,
  "cik": "0000320193",
  "ticker": "AAPL",
  "company_name": "Apple Inc.",
  "resources": {"edgar_filings": "pipeworx://edgar/company/0000320193/filings"},
  "sources_used": ["edgar", "sec-xbrl", "patents", "gleif", "usaspending", "h1b-lca"],
  "sources_failed": ["gdelt"],
  "sources_skipped": [{"source": "fda-purple-book", "reason": "not_queried", "detail": "..."}],
  "recent_filings": [{"form": "4", "date": "2026-12-03", "accession": "0001140361-26-046868", "_pipeworx_uri": "pipeworx://edgar/company/0000320193/filings/0001140361-26-046868"}],
  "fundamentals": {"Revenues": {"value": 478834000000, "unit": "USD", "period": "2026-09-26", "accession": "0000320193-26-000026", "form": "10-K"}},
  "lei": "HWUPKR0MPOU8FGXBT394",
  "patents": {"...": "..."},
  "federal_contracts": {"...": "..."},
  "hiring": {"...": "..."}
}
```

`segment_json` divides `text` given as `json_text`, so every field can be
cited by its path.

### What to check before citing it

The filings, fundamentals and LEI are keyed by the company's CIK. Some of
the other sections are matched by name, and a name can match companies that
are not this one. In the recorded profile of Apple Inc., `federal_contracts`
lists awards to Mayer Bros. Apple Products, Appleton Marine and Big Apple
Sign Corp., and its `count` and `total_value_usd` count them as Apple's. A
claim citing those totals would quote the answer faithfully and still be
wrong. A workflow drawing on these sections reads each record's own
`recipient_name` before it relies on it, or leaves them out.

A section with no data is a real "nothing found". A source in
`sources_failed` was asked and did not answer, and one in `sources_skipped`
was not asked, with the reason given; neither says there is nothing to find.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "pipeworx_entity_profile", "version": "1.0.0", "runtime": "mcp"}
  },
  "inputs": [
    {"name": "type", "source": {"value": "company"}},
    {"name": "value", "source": {"name": "company"}}
  ],
  "outputs": [
    {"name": "profile_text", "path": ["text"]}
  ]
}
```

## When Pipeworx Changes It

The tool is pinned to the input schema Pipeworx listed for `entity_profile`,
and to its listing no output schema. If Pipeworx changes either, every step
calling the tool stops, naming both digests, rather than call it with
arguments it no longer takes. Write its document again with your key set,
read what changed, and review it:

```bash
azathoth tool from-mcp --tool entity_profile --url https://gateway.pipeworx.io/pipeworx-catalog/mcp --authorization PIPEWORX_API_KEY --timeout-seconds 60
```

## Its Dependencies

Azathoth's MCP extra. Pipeworx is a service with its own terms, which a key's
holder agrees to.
