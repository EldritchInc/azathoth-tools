# segment_json

Divide a JSON value into segments a citation can name, one for each of its
leaves. A tool that answers in JSON, such as one another MCP server serves,
gives a model data to read but nothing to cite: a citation names a segment
of a text and quotes it. Run its answer through this first, and a cited
step can cite it, and Azathoth can check every citation against it.

It is an **official** tool. It computes its output from its inputs alone,
and declares nothing, so it handles `public`, `internal` and `restricted`
data.

## What It Needs

Python 3.11 or later, as `python`, and nothing else: it uses the standard
library only. It grants itself no variables.

## Inputs

```json
{
  "value": {"company": {"name": "Acme Corporation"}, "fiscal year": 2024},
  "settings": {
    "max_segments": 2000
  }
}
```

- `value`: any JSON value. Give it, or `json_text`, never both.
- `json_text`: a string holding JSON, such as a tool's text answer. It is
  read as JSON, and refused if it is not, or if it holds `NaN` or an
  infinity.
- `settings`, optional:
  - `max_segments`: the most leaves the value may have, from 1 to 20000;
    2000 by default. A value with more fails the step, rather than being
    divided in part.

## Outputs

```json
{
  "count": 2,
  "digest": "<SHA-256 of what was divided>",
  "extraction": {
    "tool": "segment_json",
    "version": "1.0.0",
    "source_digest": "<SHA-256 of what was divided>",
    "media_type": "application/json",
    "text": "company.name: Acme Corporation\n\n[\"fiscal year\"]: 2024",
    "segments": [{"id": "s1", "start": 0, "end": 30}, {"id": "s2", "start": 32, "end": 53}]
  }
}
```

- `extraction` is the value as a segmented text, as Azathoth's document
  tools write one (ADR 0113). Each leaf, a string, number, `true`,
  `false`, `null`, or an empty object or array, is one segment, written
  as its path and its value: `company.name: Acme Corporation`,
  `filings[0].form: 10-K`. A key that is not a plain identifier is
  written in brackets, as a JSON string: `["fiscal year"]: 2024`. A
  string is written as it is, not quoted, so a quote copied from the
  segment reads as the source does; every other leaf is written as JSON.
  A leaf at the root is its value alone. Segments are `s1`, `s2` and on,
  joined by a blank line, and the text is in NFC.
- Keys are taken in sorted order, and an array's items in theirs, so the
  same value is always divided the same way, whatever order its keys came
  in.
- `digest` names what was divided: the SHA-256 of `json_text`'s UTF-8
  bytes, exactly as given, or of `value` written as canonical JSON, its
  keys sorted, with no spaces. It is the extraction's `source_digest`
  too.
- `count` is how many segments it made.

Inputs it cannot use fail the step, with status 2 and the reason.

## A Step That Calls It

A step that divides what an MCP tool step, `facts`, returned:

```json
{
  "specification": {
    "requirement": {"name": "segment_json", "version": "1.0.0", "runtime": "process"}
  },
  "inputs": [
    {"name": "value", "source": {"name": "facts"}}
  ],
  "outputs": [
    {"name": "facts_source", "path": ["extraction"]}
  ]
}
```

A cited step that binds `facts_source` shows its model each segment with
its ID, and checks every citation of it with no model involved.

## Its Dependencies

None beyond Python's standard library.
