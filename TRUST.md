# How Far a Tool Is Trusted

A tool runs on the machine of whoever installs it, with their data and
their keys. This policy says how far each tool here has been checked, and
makes every tool say what it touches, so a person deciding whether to run
it knows what they are agreeing to.

Every tool's folder holds a `trust.json`:

```json
{
  "tier": "reviewed",
  "digest": "sha256:<the SHA-256 of its tool.json>",
  "side_effects": ["read"],
  "data_labels": ["public", "internal"],
  "reviewed_by": "<the GitHub login of its reviewer>"
}
```

`make check` and CI check every one against the rules below, with
`.github/scripts/check_tools.py`.

## The Tiers

### official

Written or adopted by Eldritch, Inc., and reviewed by Eldritch. Its
`reviewed_by` names the reviewer.

### reviewed

Submitted by someone else, and reviewed by Eldritch line by line against
what it declares. Its `reviewed_by` names the reviewer.

### community

Listed here, but not reviewed. Its `reviewed_by` is `null`. Install one
only after reading it yourself, and only at the digest you read.

Every tool, whatever its tier, is pinned by its `digest`: the SHA-256 of
its `tool.json`. Changing a tool changes its digest, so the change is
reviewed again before the tool keeps its tier.

## What a Tool Declares

`side_effects` lists everything a tool does beyond returning its output,
from these:

- `read`: reads something outside its inputs, such as a database, a file
  or a web page;
- `write`: creates or changes something that outlasts the run;
- `delete`: removes something;
- `send`: sends something to a person or another system, such as a
  message, an email or a webhook;
- `spend`: costs money, such as a paid API call or a purchase.

An empty list says the tool computes its output from its inputs alone.

`data_labels` lists how sensitive the data it may be given can be, as
Azathoth labels data: `public`, `internal` or `restricted`. A tool that
should never see restricted data does not list it.

Azathoth 1.8 reads these declarations, and lets an instance refuse a tool
by what it does. Until then, review enforces them.

## A Tool Runs in a Process of Its Own

Azathoth can run a tool in its own process, where the tool sees everything
Azathoth can: every key, and every database. No tool here does. Each runs
in a process of its own, seeing only the platform's base variables and the
variables its definition grants it, and those grants are part of its
digest. The check refuses a tool that would run in Azathoth's process.

A tool's source is beside its definition, as `tools/<name>/<name>.py`, and
the check refuses a definition that does not carry exactly that source, so
what is reviewed is what runs.

## Changing Tier

- A community tool becomes reviewed when Eldritch reviews it at its
  current digest, and its `trust.json` names the reviewer.
- A reviewed tool becomes official when Eldritch adopts it, and keeps it
  working with each release of Azathoth.
- A tool whose author stops answering issues, or that stops working with
  Azathoth's current release, falls back to community.

## A Tool That Says Less Than It Does

A tool whose code does anything its `trust.json` does not declare, such as
a `send` it does not list, is removed from this repository at once,
whatever its tier, and its digest is named in the issue that removes it.
A tool removed this way from someone who meant it is listed again only
after review.
