# document_search

Search a base of documents for the passages that best answer a query: the
.txt, .md and .pdf files of a folder on this machine, those under an S3
prefix, or both. A research workflow searches its own documents with it, as
it searches the web with [`web_search`](../web_search/README.md).

It is an **official** tool. It reads files, and declares `read`. It sends
nothing anywhere, so it handles `public`, `internal` and `restricted` data:
what it returns is as sensitive as the documents it read, and Azathoth
labels a run by what it was given.

## What It Needs

Python 3.11 or later, as `python`. It reads PDFs with pdfminer.six, which
`azathoth-ai[documents]` installs, and S3 with boto3, which
`azathoth-ai[worker]` installs, each only when a search needs it.

It reaches S3 with the AWS credentials, region and endpoint of the process
that runs it: it grants itself `AWS_*`, the proxy variables (`HTTP_PROXY`,
`HTTPS_PROXY`, `NO_PROXY`, and their lowercase forms), and nothing else of
Azathoth's. It checks no allow-list, so give the role that runs it exactly
the prefixes its workflows need. A folder is read with the permissions of
the process that runs it.

## Inputs

```json
{
  "query": "where does the daemon sultan sit",
  "settings": {
    "folder": "/srv/lore",
    "s3_prefix": "s3://lore/docs/",
    "count": 10,
    "max_files": 1000,
    "max_bytes": 268435456
  }
}
```

- `query`: what to search for, from 1 to 1000 characters, with at least one
  word.
- `settings`, of which `folder`, `s3_prefix`, or both must be given:
  - `folder`: a folder on the machine that runs the tool. Every .txt, .md,
    .markdown and .pdf file in it, and in the folders inside it, is
    searched, except those whose names, or whose folders' names, begin
    with a dot. Links are not followed, so a search never leaves the
    folder.
  - `s3_prefix`: an `s3://bucket/prefix` URI. Every such file under it is
    searched.
  - `count`: how many results, from 1 to 50; 10 by default.
  - `max_files`: the most files a search reads, from 1 to 10000; 1000 by
    default.
  - `max_bytes`: the most bytes a search reads, all files together, up to
    1 GiB; 256 MiB by default.

A base with more files than `max_files`, or more bytes than `max_bytes`,
fails the search, rather than searching part of it.

## Outputs

```json
{
  "query": "where does the daemon sultan sit",
  "searched": {"files": 3, "segments": 6},
  "results": [
    {
      "rank": 1,
      "score": 2.4127,
      "path": "notes/sultan.md",
      "uri": null,
      "digest": "<SHA-256 of the file's bytes>",
      "media_type": "text/markdown",
      "segment": "s1",
      "page": null,
      "text": "Azathoth is the daemon sultan,\nwho sits at the centre of infinity."
    }
  ],
  "skipped": [
    {"path": "latin.txt", "uri": null, "reason": "it is not UTF-8: unexpected end of data at byte 12."}
  ]
}
```

- `searched` counts the files read and the segments they were divided into.
- `results` are the segments that share a word with the query, best first
  by BM25, numbered from 1 by `rank`, with their `score`.
- Each names its file by its `path` in the folder or its `uri` in S3, the
  other `null`; the `digest` and `media_type` of the file; its `segment`
  and, in a PDF, its `page`; and its `text`.
- `skipped` lists the files that could not be read, such as a text file
  that is not UTF-8 or a PDF that needs a password, each with its `reason`.

Each search reads its documents afresh, so nothing is indexed or kept
between runs. A text or Markdown file is divided at its blank lines into
segments `s1`, `s2` and on. A PDF is laid out with pdfminer.six's default
layout, as `segment_pdf` lays one out, and each text box with text is one
segment, `p<PAGE>.s<N>`, counting from 1 on each page. A segment's words
are its runs of letters and digits, compared without case, and its text is
in NFC.

A failure to list an S3 prefix, too many files or bytes, or a missing
library fails the step with status 1 and the reason; inputs it cannot use
fail it with status 2.

## A Step That Calls It

```json
{
  "specification": {
    "requirement": {"name": "document_search", "version": "1.0.0", "runtime": "process"}
  },
  "inputs": [
    {"name": "query", "source": {"name": "question"}},
    {"name": "settings", "source": {"value": {"folder": "/srv/lore", "count": 5}}}
  ],
  "outputs": [
    {"name": "passages", "path": ["results"]}
  ]
}
```

## Its Dependencies

- [pdfminer.six](https://github.com/pdfminer/pdfminer.six), MIT, for PDFs.
- [boto3](https://github.com/boto/boto3), Apache 2.0, for S3.
