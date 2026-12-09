# pipeworx_company_facts

Ask [Pipeworx](https://pipeworx.io) for one financial fact about a US public
company, such as its revenue or net income, for a fiscal period you name or
the latest one it reported. Pipeworx reads it from SEC EDGAR's XBRL data, and
answers with the filing it came from, or with a named status saying why there
is no such fact. A briefing workflow runs the answer through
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

It calls `company_facts` on Pipeworx's catalog pack,
`https://gateway.pipeworx.io/pipeworx-catalog/mcp`, within 60 seconds. The
gateway's root, `/mcp`, lists every tool Pipeworx serves, in one event larger
than Azathoth 1.7.2 reads, so the tool is pinned to the pack.

## Inputs

```json
{
  "company": "AAPL",
  "attribute": "revenue",
  "period": {"type": "annual", "latest": true}
}
```

- `company`: a ticker, a 10-digit CIK, or a name. A name two filers match
  equally well is answered as `ambiguous`, naming both; give a ticker or CIK
  to be sure.
- `attribute`: one of `revenue`, `net_income`, `cash`, `gross_profit`,
  `operating_income`, `eps_diluted`, `capex`, `operating_cash_flow`,
  `long_term_debt` or `shares_outstanding`.
- `period`, optional: left out, or `{"latest": true}`, for the latest period
  reported; otherwise `{"type": "annual", "fiscal_year": 2025}`,
  `{"type": "quarterly", "fiscal_year": 2026, "fiscal_quarter": 2}`, or
  `{"end_date": "2025-12-31"}`. Fiscal years are the filer's own.

Each of these is optional too, and changes what Pipeworx answers with:

- `restatement`: `as_amended`, the default, the latest figure filed for the
  period, listing what it superseded; or `as_originally_reported`, the first.
- `basis`: `consolidated`, the only one Pipeworx answers.
- `freshness`: `cached`, the default, lets Pipeworx answer from what it
  stored before; `fresh` makes it read its source again, and refuse rather
  than answer from older data. The answer's `retrieved_at` says when it read.
- `max_age`: the oldest, in seconds, the source's own publication may be.
- `as_of`: a past instant, with its time zone, to answer exactly as Pipeworx
  answered then, from what it had recorded by that instant.
- `exclude_publishers`: publishers not to take the fact from, of `sec`,
  `fmp` and `alphavantage`.

## Outputs

Pipeworx answers with an object, which is the step's output. Shortened, from
the call recorded in `tests/fixtures/pipeworx/company_facts.json`:

```json
{
  "status": "ok",
  "entity": {"name": "Apple Inc.", "cik_padded": "0000320193", "ticker": "AAPL"},
  "fact": {
    "attribute": "revenue",
    "value": 478834000000,
    "unit": "USD",
    "period": {"type": "annual", "fiscal_year": 2026, "start": "2025-09-28", "end": "2026-09-26"},
    "reported": true,
    "concept": "RevenueFromContractWithCustomerExcludingAssessedTax",
    "source": {
      "accession": "0000320193-26-000026",
      "form": "10-K",
      "filed": "2026-11-03",
      "filing_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/0000320193-26-000026-index.htm"
    }
  },
  "period_resolution": {"...": "..."},
  "retrieved_at": "..."
}
```

Pipeworx lists no output schema for the tool, so its definition declares the
answer as `text`, as Azathoth does for any such tool. Pipeworx sends the same
answer as structured content too, and Azathoth gives a step the structured
content when there is some: the step's output is the object above, not
`text`. `segment_json` divides it the same either way.

A fact Pipeworx derived rather than read from a filing, such as a fourth
quarter worked out from the year less nine months, says `reported: false`. A
fact it has not got is a named `status`, such as `unavailable`, `ambiguous`
or `conflicting`, never a zero.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "pipeworx_company_facts", "version": "1.0.0", "runtime": "mcp"}
  },
  "inputs": [
    {"name": "company", "source": {"name": "company"}},
    {"name": "attribute", "source": {"value": "revenue"}},
    {"name": "period", "source": {"value": {"latest": true, "type": "annual"}}}
  ],
  "outputs": [
    {"name": "revenue", "path": []}
  ]
}
```

## When Pipeworx Changes It

The tool is pinned to the input schema Pipeworx listed for `company_facts`,
and to its listing no output schema. If Pipeworx changes either, every step
calling the tool stops, naming both digests, rather than call it with
arguments it no longer takes. Write its document again with your key set,
read what changed, and review it:

```bash
azathoth tool from-mcp --tool company_facts --url https://gateway.pipeworx.io/pipeworx-catalog/mcp --authorization PIPEWORX_API_KEY --timeout-seconds 60
```

## Its Dependencies

Azathoth's MCP extra. Pipeworx is a service with its own terms, which a key's
holder agrees to.
