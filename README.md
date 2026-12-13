# Azathoth Tools

Tools for [Azathoth](https://github.com/EldritchInc/azathoth), the
open-source AI workflow engine: the steps a workflow takes that are not a
model's, such as reading a database or taking work from a queue. Each tool
says how far it is trusted, and what it may touch.

## A Tool

Each tool has a folder of its own:

```text
tools/<name>/tool.json    the definition Azathoth imports
tools/<name>/<name>.py    its source, which tool.json carries (none for an MCP tool)
tools/<name>/README.md    what it does, what it needs, and an example
tools/<name>/trust.json   its trust tier, and what it declares it touches
```

`tools/<name>/tool.json` is a tool definition, as
`azathoth tool import` reads it. `tools/<name>/README.md` says what the
tool does, what it needs to run, and how a workflow calls it.

A tool runs in a process of its own, as Azathoth's `process` runtime runs
it: its inputs arrive as JSON on stdin, its output leaves as JSON on
stdout, and it sees only the platform's base variables and those its
definition grants it. Its source is `tools/<name>/<name>.py`, read and
reviewed as code, and `tool.json` carries the same source, so
`azathoth tool import` takes the tool whole. After changing a source,
`make tools` copies it into `tool.json`. The definition's digest then
changes, and the tool is reviewed again before its `trust.json` names the
new one.

A tool another server runs, such as the Pipeworx tools, is the one kind
that runs nowhere on your machine. Its `tool.json` is written by
`azathoth tool from-mcp`: it names the server's https URL, the tool, a
digest pinning the schemas the server listed, a timeout, and the variable
holding its key, and has no source. Review covers that definition, not
what the server answers; [TRUST.md](TRUST.md#a-tool-another-server-runs)
says what that means.

## The Tools

| Tool | What it does | Declares |
| --- | --- | --- |
| [`document_search`](tools/document_search/README.md) | Find the passages of a folder's or S3 prefix's documents that best answer a query | `read` |
| [`pipeworx_company_facts`](tools/pipeworx_company_facts/README.md) | Ask Pipeworx for one financial fact about a US public company, from SEC filings, with the filing it came from | `read`, `spend` |
| [`pipeworx_fred_get_series`](tools/pipeworx_fred_get_series/README.md) | Ask Pipeworx for a FRED economic time series, such as consumer prices, with its units and newest values | `read`, `spend` |
| [`pipeworx_entity_profile`](tools/pipeworx_entity_profile/README.md) | Ask Pipeworx for a company's profile from several public sources, naming which answered | `read`, `spend` |
| [`pipeworx_recent_changes`](tools/pipeworx_recent_changes/README.md) | Ask Pipeworx for a company's new SEC filings and news since a date | `read`, `spend` |
| [`publish_brief`](tools/publish_brief/README.md) | Publish only the claims of a cited draft whose citations verified and a judge supported, with every rejected claim and why | none |
| [`segment_json`](tools/segment_json/README.md) | Divide a JSON value, such as an MCP tool's answer, into citable segments, one per leaf | none |
| [`web_fetch`](tools/web_fetch/README.md) | Read one web page as text in citable segments, with its links | `read` |
| [`web_search`](tools/web_search/README.md) | Search the web with Brave Search, and return the pages found, ranked | `read`, `spend` |

## Installing One

Clone this repository, then import the tool into your Azathoth instance:

```bash
git clone https://github.com/EldritchInc/azathoth-tools.git
cd azathoth-tools
azathoth tool import tools/<name>/tool.json
```

```powershell
git clone https://github.com/EldritchInc/azathoth-tools.git
cd azathoth-tools
azathoth tool import tools/<name>/tool.json
```

Read its `README.md` and its `trust.json` first: a tool runs on your
machine, with your data.

## How Far a Tool Is Trusted

Every tool is in one of three tiers. An **official** tool is written or
adopted by Eldritch, Inc. and reviewed by it. A **reviewed** tool was
submitted by someone else and reviewed by Eldritch, and is pinned by its
digest. A **community** tool is listed here unreviewed, and is installed
only by name and digest, never by default. Whatever its tier, a tool
declares what it does: whether it reads, writes, deletes, sends or spends,
and the data labels it handles. [TRUST.md](TRUST.md) is the policy.

## Contributing

Every commit is signed off by its author, and every tool comes with its
`trust.json`. [CONTRIBUTING.md](CONTRIBUTING.md) says how to submit one.

## License

MIT; see [LICENSE](LICENSE). A tool's own dependencies keep their own
licenses, which its `README.md` names.
