"""Search a base of documents for the passages that best answer a query.

The documents are the .txt, .md, .markdown and .pdf files in a folder on
this machine, those under an S3 prefix, or both. Each search reads them
afresh, divides them into segments a citation can name, and ranks every
segment against the query by BM25, so nothing is indexed or kept between
runs.

A text or Markdown file is divided at its blank lines, into segments s1, s2
and on. A PDF is laid out with pdfminer.six, as segment_pdf lays one out,
and each text box with text is one segment, p<PAGE>.s<N>, counting from 1
on each page. Segment text is in NFC. A segment's words are its runs of
letters and digits, compared without case.

In a folder, files and folders whose names begin with a dot are left out,
and so are links, so a search never leaves the folder it was given. A file
that cannot be read, such as a text file that is not UTF-8 or a PDF that
needs a password, is listed as skipped, with why. More files than max_files,
or more bytes than max_bytes, fail the search rather than search part of
the base.

Each result names its file, by its path in the folder or its S3 URI, with
the SHA-256 of its bytes, its media type, its segment and page, the
segment's text and its score.

The tool reads PDFs with pdfminer.six, which azathoth-ai's documents extra
installs, and S3 with boto3, which its worker extra installs, each only
when it needs one. A problem with its inputs exits with status 2, and every
other failure with status 1; errors are written as UTF-8, whatever the
platform's encoding.
"""

import hashlib
import io
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

NAME: Final = "document_search"
S3_PREFIX: Final = "s3://"
MEDIA_TYPES: Final = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".pdf": "application/pdf",
}
PDF: Final = "application/pdf"

MAX_QUERY: Final = 1000
DEFAULT_COUNT: Final = 10
MAX_COUNT: Final = 50
DEFAULT_MAX_FILES: Final = 1000
MAX_FILES: Final = 10000
DEFAULT_MAX_BYTES: Final = 256 * 1024 * 1024
MAX_BYTES: Final = 1024 * 1024 * 1024

K1: Final = 1.5
B: Final = 0.75
WORD: Final = re.compile(r"[^\W_]+")
BLANK_LINES: Final = re.compile(r"\n[ \t]*\n")
MISSING_PDFMINER: Final = (
    "document_search needs pdfminer.six to read PDFs, which is not installed; "
    "install azathoth-ai[documents]."
)
MISSING_BOTO3: Final = (
    "document_search needs boto3 to read S3, which is not installed; install azathoth-ai[worker]."
)


class Failure(Exception):
    """A failure to report on stderr, with the status to exit with."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Unreadable(Exception):
    """Why one file could not be read; the file is skipped."""


@dataclass(frozen=True)
class Plan:
    """One search, as the tool's inputs ask for it."""

    query: str
    words: tuple[str, ...]
    folder: Path | None
    bucket: str | None
    prefix: str
    count: int
    max_files: int
    max_bytes: int


@dataclass(frozen=True)
class Document:
    """One file of the base, by where it is, before it is read."""

    path: str | None
    uri: str | None
    media_type: str
    size: int


@dataclass(frozen=True)
class Passage:
    """One segment of one document, with its words."""

    document: Document
    digest: str
    segment: str
    page: int | None
    text: str
    words: Counter[str]
    length: int


def words_of(
    text: str,
) -> list[str]:
    """Return a text's words: its runs of letters and digits, without case."""

    return WORD.findall(unicodedata.normalize("NFC", text).casefold())


def is_whole(
    value: object,
) -> bool:
    """Return whether a JSON value is an integer, and not a boolean."""

    return isinstance(value, int) and not isinstance(value, bool)


def parse(
    inputs: object,
) -> Plan:
    """Return the search the tool's inputs ask for."""

    query = inputs.get("query") if isinstance(inputs, dict) else None

    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY:
        raise Failure(2, f"document_search needs 'query' to be from 1 to {MAX_QUERY} characters.")

    words = tuple(dict.fromkeys(words_of(query)))

    if not words:
        raise Failure(2, "document_search needs 'query' to have a word in it.")

    settings = inputs.get("settings", {}) if isinstance(inputs, dict) else {}

    if not isinstance(settings, dict):
        raise Failure(2, "document_search needs 'settings' to be an object.")

    def whole(name: str, default: int, least: int, most: int) -> int:
        value = settings.get(name, default)

        if not is_whole(value) or not least <= value <= most:
            raise Failure(
                2, f"document_search needs '{name}' to be a whole number from {least} to {most}."
            )

        return int(value)

    folder = settings.get("folder")
    s3_prefix = settings.get("s3_prefix")

    if folder is None and s3_prefix is None:
        raise Failure(2, "document_search needs a 'folder', an 's3_prefix', or both, to search.")

    if folder is not None and (not isinstance(folder, str) or not Path(folder).is_dir()):
        raise Failure(2, f"document_search needs 'folder' to be a folder; {folder!r} is not one.")

    bucket, prefix = None, ""

    if s3_prefix is not None:
        if not isinstance(s3_prefix, str) or not s3_prefix.startswith(S3_PREFIX):
            raise Failure(2, "document_search needs 's3_prefix' to be an s3:// URI.")

        bucket, _, prefix = s3_prefix[len(S3_PREFIX) :].partition("/")

        if not bucket:
            raise Failure(2, "document_search needs 's3_prefix' to name a bucket.")

    return Plan(
        query=query,
        words=words,
        folder=Path(folder).resolve() if isinstance(folder, str) else None,
        bucket=bucket,
        prefix=prefix,
        count=whole("count", DEFAULT_COUNT, 1, MAX_COUNT),
        max_files=whole("max_files", DEFAULT_MAX_FILES, 1, MAX_FILES),
        max_bytes=whole("max_bytes", DEFAULT_MAX_BYTES, 1, MAX_BYTES),
    )


def media_type_of(
    name: str,
) -> str | None:
    """Return the media type a file's name gives it, or None for one not searched."""

    return MEDIA_TYPES.get(os.path.splitext(name)[1].lower())


def in_folder(
    folder: Path,
) -> Iterator[Document]:
    """Yield the folder's documents, in order, leaving out hidden names and links."""

    for root, folders, files in os.walk(folder, followlinks=False):
        folders[:] = sorted(name for name in folders if not name.startswith("."))

        for name in sorted(files):
            path = Path(root) / name
            media_type = media_type_of(name)

            if name.startswith(".") or media_type is None or path.is_symlink():
                continue

            yield Document(
                path=path.relative_to(folder).as_posix(),
                uri=None,
                media_type=media_type,
                size=path.stat().st_size,
            )


def s3_client() -> Any:
    """Return an S3 client, from boto3 and the credentials the tool was given."""

    try:
        import boto3  # type: ignore[import-untyped,import-not-found,unused-ignore]
    except ImportError as error:
        raise Failure(1, MISSING_BOTO3) from error

    return boto3.client("s3")


def in_s3(
    client: Any,
    bucket: str,
    prefix: str,
) -> Iterator[Document]:
    """Yield the documents under an S3 prefix, in key order."""

    from botocore import exceptions  # type: ignore[import-untyped,import-not-found,unused-ignore]

    try:
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for entry in page.get("Contents", []):
                key = entry["Key"]
                media_type = media_type_of(key)

                if media_type is not None and not key.endswith("/"):
                    yield Document(
                        path=None,
                        uri=f"{S3_PREFIX}{bucket}/{key}",
                        media_type=media_type,
                        size=int(entry.get("Size", 0)),
                    )
    except (exceptions.BotoCoreError, exceptions.ClientError) as error:
        raise Failure(
            1, f"document_search could not list {S3_PREFIX}{bucket}/{prefix}: {error}."
        ) from error


def read(
    document: Document,
    plan: Plan,
    client: Any,
) -> bytes:
    """Return a document's bytes."""

    if document.path is not None and plan.folder is not None:
        try:
            return (plan.folder / document.path).read_bytes()
        except OSError as error:
            raise Unreadable(f"it could not be read: {error.strerror or error}") from error

    from botocore import exceptions  # type: ignore[import-untyped,import-not-found,unused-ignore]

    key = (document.uri or "")[len(S3_PREFIX) + len(plan.bucket or "") + 1 :]

    try:
        body = client.get_object(Bucket=plan.bucket, Key=key)["Body"]

        try:
            return bytes(body.read())
        finally:
            body.close()
    except (exceptions.BotoCoreError, exceptions.ClientError) as error:
        raise Unreadable(f"it could not be read: {error}") from error


def text_segments(
    content: bytes,
) -> list[tuple[str, int | None, str]]:
    """Divide a text file at its blank lines; return each segment's ID, page and text."""

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise Unreadable(f"it is not UTF-8: {error.reason} at byte {error.start}") from error

    text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n"))
    blocks = [block.strip("\n") for block in BLANK_LINES.split(text) if block.strip()]

    return [
        (f"s{number}", None, unicodedata.normalize("NFC", block))
        for number, block in enumerate(blocks, start=1)
    ]


def pdf_segments(
    content: bytes,
) -> list[tuple[str, int | None, str]]:
    """Lay a PDF out; return each text box's segment ID, page and text."""

    try:
        from pdfminer import (  # type: ignore[import-untyped,import-not-found,unused-ignore]
            high_level,
            layout,
        )
    except ImportError as error:
        raise Failure(1, MISSING_PDFMINER) from error

    found: list[tuple[str, int | None, str]] = []

    try:
        for number, page in enumerate(
            high_level.extract_pages(io.BytesIO(content), laparams=layout.LAParams()), 1
        ):
            boxes = 0

            for element in page:
                if not isinstance(element, layout.LTTextContainer):
                    continue

                lines = (line.strip() for line in element.get_text().splitlines())
                text = unicodedata.normalize("NFC", "\n".join(line for line in lines if line))

                if text:
                    boxes += 1
                    found.append((f"p{number}.s{boxes}", number, text))
    except Exception as error:
        raise Unreadable(f"it could not be laid out as a PDF: {type(error).__name__}") from error

    return found


def source_of(
    document: Document,
) -> dict[str, object]:
    """Return where a document is, as the tool's output names it."""

    return {"path": document.path, "uri": document.uri}


def ranked(
    passages: list[Passage],
    plan: Plan,
) -> list[tuple[float, Passage]]:
    """Return the passages that share a word with the query, best first, by BM25."""

    if not passages:
        return []

    average = sum(passage.length for passage in passages) / len(passages) or 1.0
    holding = {word: sum(word in passage.words for passage in passages) for word in plan.words}
    scored = []

    for order, passage in enumerate(passages):
        score = 0.0

        for word in plan.words:
            frequency = passage.words.get(word, 0)

            if not frequency:
                continue

            rarity = math.log(1 + (len(passages) - holding[word] + 0.5) / (holding[word] + 0.5))
            weight = frequency + K1 * (1 - B + B * passage.length / average)
            score += rarity * frequency * (K1 + 1) / weight

        if score > 0:
            scored.append((score, order, passage))

    scored.sort(key=lambda each: (-each[0], each[1]))

    return [(score, passage) for score, _, passage in scored[: plan.count]]


def search(
    plan: Plan,
) -> dict[str, object]:
    """Read and segment every document of the base, and rank its segments."""

    client = s3_client() if plan.bucket is not None else None
    documents = list(in_folder(plan.folder)) if plan.folder is not None else []

    if plan.bucket is not None:
        documents += in_s3(client, plan.bucket, plan.prefix)

    if len(documents) > plan.max_files:
        raise Failure(
            1,
            f"document_search found {len(documents)} files to search, more than its max_files "
            f"of {plan.max_files}; search a narrower folder or prefix, or raise max_files.",
        )

    total = sum(document.size for document in documents)

    if total > plan.max_bytes:
        raise Failure(
            1,
            f"document_search found {total} bytes to search, more than its max_bytes of "
            f"{plan.max_bytes}; search a narrower folder or prefix, or raise max_bytes.",
        )

    passages: list[Passage] = []
    skipped: list[dict[str, object]] = []

    for document in documents:
        try:
            content = read(document, plan, client)
            segments = (
                pdf_segments(content) if document.media_type == PDF else text_segments(content)
            )
        except Unreadable as unreadable:
            skipped.append({**source_of(document), "reason": f"{unreadable}."})
            continue

        digest = hashlib.sha256(content).hexdigest()

        for segment, page, text in segments:
            counted = Counter(words_of(text))
            passages.append(
                Passage(document, digest, segment, page, text, counted, sum(counted.values()))
            )

    return {
        "query": plan.query,
        "searched": {"files": len(documents) - len(skipped), "segments": len(passages)},
        "results": [
            {
                "rank": rank,
                "score": round(score, 4),
                **source_of(passage.document),
                "digest": passage.digest,
                "media_type": passage.document.media_type,
                "segment": passage.segment,
                "page": passage.page,
                "text": passage.text,
            }
            for rank, (score, passage) in enumerate(ranked(passages, plan), start=1)
        ],
        "skipped": skipped,
    }


def main() -> None:
    """Search as the tool's inputs ask, and print what was found."""

    try:
        try:
            inputs = json.load(sys.stdin)
        except json.JSONDecodeError as error:
            raise Failure(
                2, f"document_search needs its inputs as a JSON object: {error}."
            ) from error

        output = search(parse(inputs))
    except Failure as failure:
        sys.stderr.buffer.write(failure.message.encode("utf-8"))
        sys.stderr.flush()
        sys.exit(failure.status)

    json.dump(output, sys.stdout)


if __name__ == "__main__":
    main()
