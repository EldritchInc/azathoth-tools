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
Azathoth can: every key, and every database. No tool here does. Each that
runs on your machine runs in a process of its own, seeing only the
platform's base variables and the variables its definition grants it,
and those grants are part of its digest. The check refuses a tool that
would run in Azathoth's process.

A tool's source is beside its definition, as `tools/<name>/<name>.py`, and
the check refuses a definition that does not carry exactly that source, so
what is reviewed is what runs.

## A Tool Another Server Runs

Some tools here run nowhere on your machine. An MCP tool calls a tool that
another server serves, over the Model Context Protocol, as Azathoth's
[Calling MCP Tools](https://github.com/EldritchInc/azathoth/blob/main/docs/mcp-tools.md)
says. Its definition holds no source: it names the server's URL, the
tool, the digest of the schemas the server listed for it, a timeout, and
the variable that holds its key. Its folder holds no `<name>.py`.

Review reads that definition, and can vouch for no more than it says:
that the tool is the one named, at the server named, called within its
timeout, and that the key leaves your machine only for that server. It
cannot vouch for what the server does with what it is sent, or for
whether what it answers is true. A tool's tier says how far its
definition was checked, never how far its answers can be believed. A
workflow that relies on them checks them, as a cited step checks every
citation against the source it names.

The check holds every MCP tool here to these rules:

- Its server is reached over `https`. A server it would start itself, with
  a command, runs code this repository does not hold, so no tool here
  starts one.
- Its server's URL says where the server is and nothing else: no user,
  password, query or fragment. Its key is named by
  `credentials.authorization`, the variable Azathoth reads when each call
  is made, and never written into the definition, a message or evidence.
- It is pinned by `schema_digest`, so a step calls the tool only while the
  server still serves it under the schemas reviewed. A server that changes
  them stops every step bound to the tool, until it is reviewed again.
- It sets `timeout_seconds`, and grants no environment variables, since a
  server it reaches over the network is sent none.
- Its `trust.json` declares `read`, since it reads what the server answers,
  and `spend` whenever the service bills for calls. It never lists
  `restricted`, since whatever it is given leaves this machine for the
  server.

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
