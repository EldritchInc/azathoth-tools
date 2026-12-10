# publish_brief

Publish only the claims of a cited draft that both hold up: every citation
Azathoth checked verified, and a judge said the claim is supported. It is
the last step of a briefing workflow, after a cited step has drafted claims
from what [`segment_json`](../segment_json/README.md) divided and a judge
step has weighed each one, and it decides nothing a model could sway.

It is an **official** tool. It computes its output from its inputs alone,
and declares nothing, so it handles `public`, `internal` and `restricted`
data.

## What It Needs

Python 3.11 or later, as `python`, and nothing else: it uses the standard
library only. It grants itself no variables. The citations it reads are
checked by Azathoth's cited steps, as of Azathoth 1.7.3 against anything a
workflow fetched (ADR 0168).

## Inputs

```json
{
  "draft": {
    "title": "Apple Inc., briefly",
    "claims": [
      {
        "id": "c1",
        "text": "Apple reported $478.8 billion in revenue for fiscal 2026.",
        "citations": [
          {"source": "facts", "segment": "s111", "quote": "478834000000", "status": "verified", "anchor": {"digest": "<SHA-256 of what was cited>", "...": "..."}}
        ]
      }
    ]
  },
  "verdicts": [
    {"claim": "c1", "verdict": "supported", "reason": "fact.value is the revenue, in USD."}
  ]
}
```

- `draft`: a cited step's reply, after Azathoth checked it: a `title`, and
  `claims`, each with a unique `id`, its `text`, and its `citations`. A
  citation the step made of exactly `source`, `segment` and `quote` is
  replaced by Azathoth with its check: the citation, its `status`, and,
  when its quote was found, an `anchor` naming the `digest` of what it
  quotes. Give the step `"on_unverified": "keep"`, so a citation that does
  not verify reaches this tool to be rejected, rather than failing the step.
- `verdicts`: a judge step's verdicts, each naming its `claim` by ID, its
  `verdict`, and the `reason` for it.

## Outputs

```json
{
  "brief": "# Apple Inc., briefly\n\n- Apple reported $478.8 billion in revenue for fiscal 2026. [1]\n\n## Sources\n\n1. `facts` s111: \"478834000000\", sha256:8e262d98ddc6\n",
  "published": [{"id": "c1", "text": "Apple reported $478.8 billion in revenue for fiscal 2026.", "sources": [1]}],
  "rejected": [
    {"id": "c3", "text": "Apple holds 3,715 federal contracts.", "by": "judge", "reason": "unsupported: The federal contracts it lists went to other companies."}
  ],
  "sources": [{"number": 1, "source": "facts", "segment": "s111", "quote": "478834000000", "digest": "<SHA-256 of what was cited>"}],
  "counts": {"claims": 2, "published": 1, "rejected": 1, "unmatched_verdicts": 0}
}
```

A claim is published, and listed in `published` with the numbers of the
sources it cites, only when all of these hold:

- it cites at least one source;
- every citation it makes was checked by Azathoth, and verified:
  `verified`, or `verified_normalized`;
- the judge gave it exactly one verdict, and that verdict is `supported`.

Every other claim is in `rejected`, with `by` saying who rejected it and
`reason` saying why, checked in this order:

- `citation`: it cites nothing; or a citation was never checked, because it
  is not exactly a source, segment and quote; or its quote is not in the
  segment it names, with the status Azathoth gave it;
- `not judged`: the judge gave it no verdict;
- `judged twice`: the judge gave it more than one, even if they agree;
- `judge`: the judge said anything but `supported`, followed by its reason.

`brief` is the published claims in Markdown, in the draft's order, each
followed by the numbers of the sources it cites, then the sources: each
one's name, segment and quote, and the first 12 characters of the digest of
what it quotes. `sources` lists the same, each digest whole, numbered by
first citation, and each source, segment and quote once. A brief with
nothing published says so. `counts` counts the claims, the published, the
rejected, and the verdicts naming no claim of the draft,
`unmatched_verdicts`.

A draft or verdicts it cannot read fail the step, with status 2 and the
reason.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "publish_brief", "version": "1.0.0", "runtime": "process"}
  },
  "inputs": [
    {"name": "draft", "source": {"name": "draft"}},
    {"name": "verdicts", "source": {"name": "verdicts"}}
  ],
  "outputs": [
    {"name": "brief", "path": ["brief"]},
    {"name": "rejected", "path": ["rejected"]}
  ]
}
```

## Its Dependencies

None beyond Python's standard library.
