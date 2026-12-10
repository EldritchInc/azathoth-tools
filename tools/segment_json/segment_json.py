"""Divide a JSON value into segments a citation can name, one for each of its leaves.

A tool that answers in JSON, such as one another MCP server serves, says
nothing a citation can point at: a citation names a segment of a text, and
quotes it. This turns the value into that text. Each leaf, a string, number,
true, false, null, or an empty object or array, becomes one segment of its
own, written as its path and its value:

    company.name: Acme Corporation
    filings[0].accession: 0000950170-24-012345
    ["fiscal year"]: 2024

The value is given as `source`: a string is read as the JSON it holds, such
as a tool's text answer, and any other value is divided as it is. A string
leaf is written as it is, not quoted, so a quote copied from the segment
reads as the source does; every other leaf is written as JSON. A leaf at the
root is written as its value alone, and an empty string there as `""`, so no
segment is empty.

An object's keys are taken in sorted order, an array's items in theirs, so
the same value is always divided the same way, whatever order its keys
arrived in. Segments are named s1, s2, and so on, and joined by a blank line.
The text is in NFC.

The digest names what was divided: the SHA-256 of a string's UTF-8 bytes, as
given, or of any other value written as canonical JSON, its keys sorted, with
no spaces, as Azathoth works it out for the input a tool names its extraction
source (ADR 0168). Whatever the value holds is returned as a segmented text,
as Azathoth's document tools write one (ADR 0113), with that digest, so
Azathoth 1.7.3 and later keep both the source and its extraction, and a
cited step can cite it.

The tool uses Python's standard library only, and computes its output from
its inputs alone. A problem with its inputs exits with status 2; errors are
written as UTF-8, whatever the platform's encoding.
"""

import hashlib
import json
import re
import sys
import unicodedata
from typing import Final, NoReturn

NAME: Final = "segment_json"
VERSION: Final = "1.1.0"
MEDIA_TYPE: Final = "application/json"

DEFAULT_MAX_SEGMENTS: Final = 2000
MAX_SEGMENTS: Final = 20000

IDENTIFIER: Final = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
"""A key written after a dot; any other is written in brackets, as a JSON string."""

SEPARATOR: Final = "\n\n"


class Failure(Exception):
    """A problem with the tool's inputs, to report on stderr with the status to exit with."""

    def __init__(
        self,
        status: int,
        message: str,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def refuse_constant(
    name: str,
) -> NoReturn:
    """Refuse NaN and the infinities, which are not JSON."""

    raise Failure(2, f"{NAME} needs a string 'source' to hold JSON; {name} is not JSON.")


def canonical(
    value: object,
) -> bytes:
    """Return a value as canonical JSON: its keys sorted, no spaces, UTF-8."""

    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def parse(
    inputs: object,
) -> tuple[object, str, int]:
    """Return the value the inputs give, its digest, and the most segments it may make."""

    if not isinstance(inputs, dict) or "source" not in inputs:
        raise Failure(2, f"{NAME} needs 'source': a JSON value, or a string holding JSON.")

    settings = inputs.get("settings", {})

    if not isinstance(settings, dict):
        raise Failure(2, f"{NAME} needs 'settings' to be an object.")

    most = settings.get("max_segments", DEFAULT_MAX_SEGMENTS)

    if isinstance(most, bool) or not isinstance(most, int) or not 1 <= most <= MAX_SEGMENTS:
        raise Failure(
            2, f"{NAME} needs 'max_segments' to be a whole number from 1 to {MAX_SEGMENTS}."
        )

    source = inputs["source"]

    if not isinstance(source, str):
        return source, hashlib.sha256(canonical(source)).hexdigest(), most

    try:
        value = json.loads(source, parse_constant=refuse_constant)
    except json.JSONDecodeError as error:
        raise Failure(2, f"{NAME} needs a string 'source' to hold JSON: {error}.") from error
    except RecursionError as error:
        raise Failure(2, f"{NAME} found 'source' nested too deeply to read.") from error

    return value, hashlib.sha256(source.encode("utf-8")).hexdigest(), most


def step(
    path: str,
    key: str | int,
) -> str:
    """Return the path to one member of an object or item of an array."""

    if isinstance(key, int):
        return f"{path}[{key}]"

    if IDENTIFIER.match(key):
        return f"{path}.{key}" if path else key

    return f"{path}[{json.dumps(key, ensure_ascii=False)}]"


def written(
    value: object,
) -> str:
    """Return a leaf as a segment shows it: a string as it is, anything else as JSON."""

    if isinstance(value, str):
        return value

    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def leaves(
    value: object,
    most: int,
) -> list[str]:
    """Return a value's leaves, each as its path and value, in order.

    The value is walked without recursion, so its depth is bounded only by
    what could be read.
    """

    found: list[str] = []
    pending: list[tuple[str, object]] = [("", value)]

    while pending:
        path, current = pending.pop()

        if isinstance(current, dict) and current:
            members = [(step(path, key), current[key]) for key in sorted(current)]
            pending.extend(reversed(members))
            continue

        if isinstance(current, list) and current:
            items = [(step(path, index), item) for index, item in enumerate(current)]
            pending.extend(reversed(items))
            continue

        if len(found) == most:
            raise Failure(2, f"{NAME} found more than its max_segments of {most} leaves.")

        shown = written(current)
        found.append(f"{path}: {shown}" if path else shown or '""')

    return found


def segmented(
    blocks: list[str],
    digest: str,
) -> dict[str, object]:
    """Return blocks of text as a segmented text: joined by blank lines, one segment each."""

    normalized = [unicodedata.normalize("NFC", block) for block in blocks]
    segments = []
    position = 0

    for number, block in enumerate(normalized, start=1):
        start = position + (len(SEPARATOR) if number > 1 else 0)
        segments.append({"id": f"s{number}", "start": start, "end": start + len(block)})
        position = start + len(block)

    return {
        "tool": NAME,
        "version": VERSION,
        "source_digest": digest,
        "media_type": MEDIA_TYPE,
        "text": SEPARATOR.join(normalized),
        "segments": segments,
    }


def divide(
    inputs: object,
) -> dict[str, object]:
    """Return the tool's output for its inputs."""

    value, digest, most = parse(inputs)
    blocks = leaves(value, most)

    return {
        "count": len(blocks),
        "digest": digest,
        "extraction": segmented(blocks, digest),
    }


def main() -> None:
    """Divide the value the tool's inputs give, and print it."""

    try:
        try:
            inputs = json.load(sys.stdin)
        except json.JSONDecodeError as error:
            raise Failure(2, f"{NAME} needs its inputs as a JSON object: {error}.") from error

        output = divide(inputs)
    except Failure as failure:
        sys.stderr.buffer.write(failure.message.encode("utf-8"))
        sys.stderr.flush()
        sys.exit(failure.status)

    json.dump(output, sys.stdout)


if __name__ == "__main__":
    main()
