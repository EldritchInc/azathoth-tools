# pipeworx_fred_get_series

Ask [Pipeworx](https://pipeworx.io) for a time series from FRED, the
Federal Reserve Bank of St. Louis's economic data, by its series ID: consumer
prices (`CPIAUCSL`), the unemployment rate (`UNRATE`), the federal funds
rate (`FEDFUNDS`), and hundreds of thousands more. It answers with the
series' newest values and their dates, its title, units and frequency, and
how many values FRED holds. A briefing workflow runs the answer through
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

It calls `fred_get_series` on Pipeworx's FRED pack,
`https://gateway.pipeworx.io/fred/mcp`, within 60 seconds.

**No FRED key is ever given.** Pipeworx lists the tool with a required
`_apiKey`, a FRED API key, among its inputs. A key given as a tool input is
written wherever the input is: into the workflow, or into every run's
records. So this tool's definition takes no such input, and accepts no input
it does not name. Pipeworx's gateway supplies FRED's key itself to a caller
holding a Pipeworx key: the answer this tool was reviewed with was recorded
without one. Azathoth 1.7 does not check a step's inputs against a tool's
schema when it runs, so a workflow must not bind `_apiKey` either.

## Inputs

```json
{"series_id": "CPIAUCSL", "limit": 15}
```

- `series_id`: the FRED series ID. Guessed IDs for other countries' series
  often do not exist; FRED's own search gives the real one.
- `limit`, optional: how many values, newest first, from 1 to 100,000; 20
  when left out.
- `sort_order`, optional: `desc`, newest first, the default, or `asc`.
- `observation_start` and `observation_end`, optional: the first and last
  dates to answer for, as `YYYY-MM-DD`; `start_date` and `end_date` are the
  same.
- `frequency`, optional: to aggregate to a coarser frequency, `d`, `w`,
  `bw`, `m`, `q`, `sa` or `a`, or the word for one.
- `units`, optional: a transformation of the values, such as `pc1` for the
  percent change from a year before; `lin`, the values as FRED holds them,
  when left out.
- `as_of`, optional: a past date, to answer with the values as FRED
  published them on that date rather than as since revised;
  `realtime_start` and `realtime_end` give a window of publication dates
  instead.

## Outputs

Pipeworx answers with an object, which is the step's output. Shortened, from
the call recorded in `tests/fixtures/pipeworx/fred_get_series.json`:

```json
{
  "series_id": "CPIAUCSL",
  "series_title": "Consumer Price Index for All Urban Consumers: All Items in U.S. City Average",
  "units": "Index 1982-1984=100",
  "frequency": "Monthly",
  "count": 959,
  "returned": 15,
  "truncated": true,
  "observation_order": "newest_first",
  "observation_start": "1947-01-01",
  "observation_end": "2026-11-01",
  "observations": [
    {"date": "2026-11-01", "value": "337.196", "value_numeric": 337.196},
    {"date": "2026-10-01", "value": "337.476", "value_numeric": 337.476},
    {"date": "2025-10-01", "value": null, "value_numeric": null}
  ],
  "note": "Showing the 15 most recent of 959 observations (newest first); raise `limit` for more.",
  "vintage_basis": "latest revised values as of 2026-12-10; ..."
}
```

- `series_title`, `units` and `frequency` say what the values are. When a
  transformation was asked for, `units` names it, `units_requested` gives
  its code, and `series_units` keeps the series' own unit.
- `observations` holds each value with its date, newest first unless
  `observation_order` says otherwise. A value is a string, as FRED gives it,
  or null for a date FRED has none for, never a zero: the recorded answer has
  no value for October 2025. `value_numeric` is the same value as a number,
  and null whenever `value` is.
- `count` is how many values FRED holds for the window, and `returned` how
  many are in `observations`; `truncated` is true when fewer were returned,
  and `note` says so.
- `observation_start` and `observation_end` are the first and last dates the
  series covers; `requested_start` and `requested_end` echo the dates asked
  for, when there were some.
- `vintage` is the publication window answered from, present only when
  `as_of` or a realtime window was given. Otherwise the values are FRED's
  latest revision, which can differ from what was first published.

Pipeworx's answer also says `source`, a `statement` summing it up, when FRED
`last_updated` the series, and, for a series FRED has stopped updating,
`series_status`, whose latest value is not a current one. Pipeworx lists an
output schema for this tool, unlike its catalog pack's, and the definition
carries it; Azathoth 1.7 does not check an answer against it.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "pipeworx_fred_get_series", "version": "1.0.1", "runtime": "mcp"}
  },
  "inputs": [
    {"name": "series_id", "source": {"value": "CPIAUCSL"}},
    {"name": "limit", "source": {"value": 15}}
  ],
  "outputs": [
    {"name": "cpi", "path": []}
  ]
}
```

## When Pipeworx Changes It

The tool is pinned to the input and output schemas Pipeworx listed for
`fred_get_series`, `_apiKey` among them, as recorded in
`tests/fixtures/pipeworx/fred_get_series.listed.json`. If Pipeworx changes
either, every step calling the tool stops, naming both digests, rather than
call it with arguments it no longer takes. Write its document again with
your key set, read what changed, take `_apiKey` out of the definition's
inputs again, and review it:

```bash
azathoth tool from-mcp --tool fred_get_series --url https://gateway.pipeworx.io/fred/mcp --authorization PIPEWORX_API_KEY --timeout-seconds 60
```

## Changes

- **1.0.1**, December 14, 2026. Pipeworx added `value_numeric` to each
  observation, an optional number beside `value`, and changed nothing else.
  Its listing no longer matched the schemas 1.0.0 was pinned to, so
  Azathoth refused to call it, and every step bound to 1.0.0 stopped. 1.0.1
  is pinned to the new listing, after review, and its answer was recorded
  again under that pin. A workflow moves to it by naming version 1.0.1. As
  first merged, 1.0.1 kept 1.0.0's implementation ID, and Azathoth refused
  to import it beside 1.0.0; its implementation ID is now the one its new
  pin gives it, as `azathoth tool from-mcp` makes it.
- **1.0.0**, December 11, 2026. The first version.

## Its Dependencies

Azathoth's MCP extra. Pipeworx and FRED are services with their own terms,
which a key's holder agrees to.
