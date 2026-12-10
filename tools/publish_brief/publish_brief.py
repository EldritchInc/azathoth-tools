"""Publish only the claims of a cited draft that its citations and a judge both support.

A cited step's draft names its claims, each with citations Azathoth has
already checked against the sources it cites, with no model involved: each
citation carries its `status`, and an `anchor` saying where its quote is
when it was found. A judge, a step of its own, says of each claim whether
what it cites supports it. This tool decides nothing a model could sway: it
keeps a claim only when the claim cites at least one source, every citation
it makes verified, and the judge gave it exactly one verdict, `supported`.

Every other claim is rejected, naming who rejected it and why:

- `citation`: it cites nothing, or a citation was never checked, or its
  quote is not in the segment it names;
- `not judged`: the judge said nothing of it;
- `judged twice`: the judge gave it more than one verdict;
- `judge`: the judge did not say it was supported, in the judge's words.

A verdict naming no claim of the draft is counted, not dropped.

The kept claims are written as a brief in Markdown, each followed by the
numbers of the sources it cites, then the sources: the source's name, the
segment, the quote, and the digest of what was cited. The tool uses
Python's standard library only, and computes its output from its inputs
alone. A draft or verdicts it cannot read exit with status 2; errors are
written as UTF-8, whatever the platform's encoding.
"""

import json
import sys
from dataclasses import dataclass
from typing import Final

NAME: Final = "publish_brief"

VERIFIED: Final = ("verified", "verified_normalized")
"""The statuses Azathoth gives a citation whose quote it found."""

SUPPORTED: Final = "supported"

CITATION: Final = "citation"
NOT_JUDGED: Final = "not judged"
JUDGED_TWICE: Final = "judged twice"
JUDGE: Final = "judge"

DIGEST_SHOWN: Final = 12
"""How many characters of a source's digest the brief shows; the output keeps it whole."""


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


@dataclass(frozen=True)
class Claim:
    """One claim of the draft: its ID, its text, and its citations as Azathoth checked them."""

    id: str
    text: str
    citations: tuple[object, ...]


def claims_of(
    draft: object,
) -> tuple[str, tuple[Claim, ...]]:
    """Return a draft's title and claims.

    Raises:
        Failure: The draft is not an object with a title and a list of
            claims, each with a unique ID, its text and a list of citations.
    """

    if not isinstance(draft, dict):
        raise Failure(2, f"{NAME} needs 'draft' to be an object with 'title' and 'claims'.")

    title = draft.get("title")
    listed = draft.get("claims")

    if not isinstance(title, str) or not title.strip():
        raise Failure(2, f"{NAME} needs the draft's 'title' to be a string, not empty.")

    if not isinstance(listed, list):
        raise Failure(2, f"{NAME} needs the draft's 'claims' to be a list.")

    claims: list[Claim] = []
    seen: set[str] = set()

    for index, entry in enumerate(listed):
        if not isinstance(entry, dict):
            raise Failure(2, f"{NAME} needs claim {index} to be an object.")

        identifier = entry.get("id")
        text = entry.get("text")
        citations = entry.get("citations", [])

        if not isinstance(identifier, str) or not identifier:
            raise Failure(2, f"{NAME} needs claim {index} to have an 'id' that is a string.")

        if identifier in seen:
            raise Failure(2, f"{NAME} found two claims with the id {identifier!r}.")

        if not isinstance(text, str) or not text.strip():
            raise Failure(2, f"{NAME} needs claim {identifier!r} to have its 'text'.")

        if not isinstance(citations, list):
            raise Failure(2, f"{NAME} needs claim {identifier!r}'s 'citations' to be a list.")

        seen.add(identifier)
        claims.append(Claim(id=identifier, text=text.strip(), citations=tuple(citations)))

    return title.strip(), tuple(claims)


def verdicts_of(
    verdicts: object,
) -> list[dict[str, object]]:
    """Return the judge's verdicts.

    Raises:
        Failure: They are not a list of objects, each naming its claim.
    """

    if not isinstance(verdicts, list):
        raise Failure(2, f"{NAME} needs 'verdicts' to be a list.")

    for index, verdict in enumerate(verdicts):
        if not isinstance(verdict, dict) or not isinstance(verdict.get("claim"), str):
            raise Failure(2, f"{NAME} needs verdict {index} to be an object naming its 'claim'.")

    return [dict(verdict) for verdict in verdicts]


def citation_problem(
    claim: Claim,
) -> str | None:
    """Return why a claim's citations do not hold it up, or None when they do."""

    if not claim.citations:
        return "it cites nothing."

    for citation in claim.citations:
        if not isinstance(citation, dict) or "status" not in citation:
            return "a citation was never checked: it is not a source, segment and quote."

        status = citation["status"]

        if status not in VERIFIED:
            source = citation.get("source")
            segment = citation.get("segment")
            quote = citation.get("quote")

            return f"its quote {quote!r} of {source} {segment} was not found there ({status})."

    return None


def rejection(
    claim: Claim,
    verdicts: list[dict[str, object]],
) -> tuple[str, str] | None:
    """Return who rejects a claim and why, or None when it is published."""

    problem = citation_problem(claim)

    if problem is not None:
        return CITATION, problem

    if not verdicts:
        return NOT_JUDGED, "the judge gave no verdict on it."

    if len(verdicts) > 1:
        return JUDGED_TWICE, f"the judge gave it {len(verdicts)} verdicts."

    (verdict,) = verdicts

    said = verdict.get("verdict")

    if said != SUPPORTED:
        reason = verdict.get("reason")
        named = said if isinstance(said, str) and said.strip() else "no verdict"
        why = reason.strip() if isinstance(reason, str) and reason.strip() else "it gave no reason"

        return JUDGE, f"{named}: {why}"

    return None


def source_key(
    citation: dict[str, object],
) -> tuple[str, str, str]:
    """Return what makes two citations the same source: its name, segment and quote."""

    return (str(citation.get("source")), str(citation.get("segment")), str(citation.get("quote")))


def digest_of(
    citation: dict[str, object],
) -> str | None:
    """Return the digest of what a citation quotes, as its anchor names it."""

    anchor = citation.get("anchor")
    digest = anchor.get("digest") if isinstance(anchor, dict) else None

    return digest if isinstance(digest, str) else None


def publish(
    inputs: object,
) -> dict[str, object]:
    """Return the tool's output for its inputs."""

    if not isinstance(inputs, dict):
        raise Failure(2, f"{NAME} needs its inputs as a JSON object.")

    title, claims = claims_of(inputs.get("draft"))
    verdicts = verdicts_of(inputs.get("verdicts"))
    ids = {claim.id for claim in claims}
    by_claim: dict[str, list[dict[str, object]]] = {}

    for verdict in verdicts:
        by_claim.setdefault(str(verdict["claim"]), []).append(verdict)

    numbers: dict[tuple[str, str, str], int] = {}
    sources: list[dict[str, object]] = []
    shown: list[tuple[int, str, str, str, str | None]] = []
    published: list[dict[str, object]] = []
    lines: list[tuple[str, list[int]]] = []
    rejected: list[dict[str, object]] = []

    for claim in claims:
        refused = rejection(claim, by_claim.get(claim.id, []))

        if refused is not None:
            by, reason = refused
            rejected.append({"id": claim.id, "text": claim.text, "by": by, "reason": reason})
            continue

        cited: list[int] = []

        for citation in claim.citations:
            if not isinstance(citation, dict):
                continue

            key = source_key(citation)

            if key not in numbers:
                numbers[key] = len(numbers) + 1
                digest = digest_of(citation)
                shown.append((numbers[key], *key, digest))
                sources.append(
                    {
                        "number": numbers[key],
                        "source": key[0],
                        "segment": key[1],
                        "quote": key[2],
                        "digest": digest,
                    }
                )

            if numbers[key] not in cited:
                cited.append(numbers[key])

        published.append({"id": claim.id, "text": claim.text, "sources": cited})
        lines.append((claim.text, cited))

    return {
        "brief": brief(title, lines, shown),
        "published": published,
        "rejected": rejected,
        "sources": sources,
        "counts": {
            "claims": len(claims),
            "published": len(published),
            "rejected": len(rejected),
            "unmatched_verdicts": sum(
                len(listed) for claim, listed in by_claim.items() if claim not in ids
            ),
        },
    }


def brief(
    title: str,
    claims: list[tuple[str, list[int]]],
    sources: list[tuple[int, str, str, str, str | None]],
) -> str:
    """Return the published claims as Markdown, each followed by the sources it cites."""

    lines = [f"# {title}", ""]

    if not claims:
        lines.append("No claim in the draft was supported by what it cites.")

        return "\n".join(lines) + "\n"

    for text, cited in claims:
        lines.append(f"- {text} " + "".join(f"[{number}]" for number in cited))

    lines += ["", "## Sources", ""]

    for number, source, segment, quote, digest in sources:
        named = f", sha256:{digest[:DIGEST_SHOWN]}" if digest is not None else ""
        lines.append(
            f"{number}. `{source}` {segment}: {json.dumps(quote, ensure_ascii=False)}{named}"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    """Publish what the tool's inputs support, and print it."""

    try:
        try:
            inputs = json.load(sys.stdin)
        except json.JSONDecodeError as error:
            raise Failure(2, f"{NAME} needs its inputs as a JSON object: {error}.") from error

        output = publish(inputs)
    except Failure as failure:
        sys.stderr.buffer.write(failure.message.encode("utf-8"))
        sys.stderr.flush()
        sys.exit(failure.status)

    json.dump(output, sys.stdout)


if __name__ == "__main__":
    main()
