"""Check that every tool says how far it is trusted and what it touches (TRUST.md).

    python .github/scripts/check_tools.py [ROOT]

Each folder under `tools/` must hold `tool.json`, `README.md` and
`trust.json`. A tool runs in a process of its own, never in Azathoth's, and
its definition carries exactly the source beside it, `<name>.py`, so what is
reviewed is what runs. A tool another server runs is reached over https,
pinned to its schemas, bounded by a timeout, given its key only by the name
of a variable, never handed restricted data, and declares that it reads.
Its trust names a tier, the digest of its `tool.json`, the side effects and
data labels it declares, and, unless it is a community tool, who reviewed
it. Each tool that breaks a rule is named, and the check fails.
"""

import hashlib
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

TIERS: Final = ("official", "reviewed", "community")
"""How far a tool is trusted, most first."""

SIDE_EFFECTS: Final = ("read", "write", "delete", "send", "spend")
"""What a tool may do beyond returning its output."""

LABELS: Final = ("public", "internal", "restricted")
"""How sensitive the data a tool handles may be, as Azathoth labels it."""

FIELDS: Final = ("tier", "digest", "side_effects", "data_labels", "reviewed_by")
"""What `trust.json` holds, and nothing else."""

FILES: Final = ("tool.json", "README.md", "trust.json")
"""What each tool's folder holds."""

PROCESS: Final = "process"
"""The runtime that runs a tool's source in a process of its own."""

IN_PROCESS: Final = "python"
"""The runtime that runs a tool's source in Azathoth's own process."""

MCP: Final = "mcp"
"""The runtime that calls a tool another server serves over MCP."""

SCHEMA_DIGEST: Final = re.compile(r"^[0-9a-f]{64}$")
"""How an MCP tool's pinned schemas are named: their SHA-256, in lowercase hex."""


def either(
    names: Sequence[str],
    conjunction: str = "or",
) -> str:
    """Return names as English: "a, b or c"."""

    return f"{', '.join(names[:-1])} {conjunction} {names[-1]}"


def digest_of(
    path: Path,
) -> str:
    """Return the digest a tool's definition is pinned by."""

    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def implementations_of(
    folder: Path,
) -> list[dict[str, object]] | str:
    """Return a tool's implementations, or why its definition cannot be read."""

    path = folder / "tool.json"

    if not path.is_file():
        return []

    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return f"tool.json is not JSON: {error}."

    implementations = document.get("implementations", []) if isinstance(document, dict) else []

    return [
        implementation
        for implementation in (implementations if isinstance(implementations, list) else [])
        if isinstance(implementation, dict)
    ]


def source_problems(
    folder: Path,
    implementations: Sequence[Mapping[str, object]],
) -> list[str]:
    """Return why a tool's definition does not run exactly the source beside it."""

    beside = folder / f"{folder.name}.py"
    source = beside.read_text(encoding="utf-8") if beside.is_file() else None
    found = []

    for implementation in implementations:
        identifier = implementation.get("id")
        runtime = implementation.get("runtime")

        if runtime == IN_PROCESS:
            found.append(
                f"implementation {identifier} runs in Azathoth's own process; "
                "a tool here runs in a process of its own."
            )
        elif runtime == PROCESS and source is None and "source" in implementation:
            found.append(
                f"implementation {identifier} runs a source, but {beside.name} is not beside it."
            )
        elif runtime == PROCESS and implementation.get("source") != source:
            found.append(
                f"implementation {identifier} does not carry {beside.name}; "
                "run make tools, then review its digest."
            )

    return found


def binding_problems(
    implementation: Mapping[str, object],
) -> list[str]:
    """Return why one MCP implementation breaks the rules for a tool another server runs."""

    identifier = implementation.get("id")
    named = f"implementation {identifier}"
    binding = implementation.get("mcp")

    if not isinstance(binding, dict):
        return [f"{named} names no MCP binding."]

    found = []
    server = binding.get("server")
    server = server if isinstance(server, dict) else {}

    if "command" in server:
        found.append(
            f"{named} starts its MCP server with a command; a tool here reaches its server "
            "over https, so it runs no code this repository does not hold."
        )
    else:
        url = server.get("url")
        parts = urlsplit(url) if isinstance(url, str) else None

        if parts is None or parts.scheme != "https" or not parts.hostname:
            found.append(f"{named} reaches its MCP server at {url!r}, not an https URL.")
        elif parts.username is not None or parts.password is not None or parts.query:
            found.append(
                f"{named} carries something in its server's URL beyond where it is; "
                "a key is named by credentials.authorization, and read when each call is made."
            )
        elif parts.fragment:
            found.append(f"{named} reaches its MCP server at a URL with a fragment.")

    tool = binding.get("tool")

    if not isinstance(tool, str) or not tool:
        found.append(f"{named} names no tool its MCP server serves.")

    schema_digest = binding.get("schema_digest")

    if not isinstance(schema_digest, str) or SCHEMA_DIGEST.match(schema_digest) is None:
        found.append(f"{named} pins no schemas; its schema_digest is 64 lowercase hex characters.")

    timeout = implementation.get("timeout_seconds")

    if isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0:
        found.append(f"{named} sets no timeout_seconds; a call of another server is bounded.")

    if implementation.get("environment"):
        found.append(
            f"{named} grants environment variables; a server reached over https is sent none."
        )

    return found


def remote_problems(
    folder: Path,
    implementations: Sequence[Mapping[str, object]],
    trust: Mapping[str, object] | None,
) -> list[str]:
    """Return why a tool another server runs breaks the rules for one; empty when it does not."""

    remote = [each for each in implementations if each.get("runtime") == MCP]

    if not remote:
        return []

    found = [problem for each in remote for problem in binding_problems(each)]
    beside = folder / f"{folder.name}.py"

    if beside.is_file() and all(each.get("runtime") == MCP for each in implementations):
        found.append(f"{beside.name} is beside a tool another server runs, which runs no source.")

    if trust is None:
        return found

    side_effects = trust.get("side_effects")
    labels = trust.get("data_labels")

    if isinstance(side_effects, list) and "read" not in side_effects:
        found.append("a tool another server runs declares read: it reads what that server says.")

    if isinstance(labels, list) and "restricted" in labels:
        found.append(
            "a tool another server runs sends what it is given to that server, so it never "
            "handles restricted data."
        )

    return found


def problems(
    folder: Path,
) -> list[str]:
    """Return why one tool's folder breaks TRUST.md's rules; empty when it does not."""

    found = [f"has no {name}." for name in FILES if not (folder / name).is_file()]
    implementations = implementations_of(folder)

    if isinstance(implementations, str):
        found.append(implementations)
        implementations = []

    found += source_problems(folder, implementations)

    if not (folder / "trust.json").is_file():
        return found + remote_problems(folder, implementations, None)

    try:
        trust = json.loads((folder / "trust.json").read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return [*found, f"trust.json is not JSON: {error}."]

    if not isinstance(trust, dict):
        return [*found, "trust.json is not an object."]

    found += [f"trust.json has no {name}." for name in FIELDS if name not in trust]
    found += [
        f"trust.json has {name}, which TRUST.md does not define."
        for name in trust
        if name not in FIELDS
    ]
    tier = trust.get("tier")

    if "tier" in trust and tier not in TIERS:
        found.append(f"tier is {tier!r}, not {either(TIERS)}.")

    if "digest" in trust and (folder / "tool.json").is_file():
        expected = digest_of(folder / "tool.json")

        if trust["digest"] != expected:
            found.append(f"digest does not match tool.json, whose digest is {expected}.")

    for field, allowed in (("side_effects", SIDE_EFFECTS), ("data_labels", LABELS)):
        values = trust.get(field, [])

        if not isinstance(values, list):
            found.append(f"{field} is not a list.")
            continue

        found += [
            f"{field} names {value!r}, not one of {either(allowed)}."
            for value in values
            if value not in allowed
        ]

    if "data_labels" in trust and trust["data_labels"] == []:
        found.append("data_labels names none; a tool handles public data at least.")

    reviewer = trust.get("reviewed_by")

    if tier in ("official", "reviewed") and not (isinstance(reviewer, str) and reviewer):
        found.append(f"a {tier} tool names who reviewed it, as reviewed_by.")

    if tier == "community" and reviewer is not None:
        found.append("a community tool has not been reviewed; its reviewed_by is null.")

    return found + remote_problems(folder, implementations, trust)


def main(
    arguments: Sequence[str],
) -> int:
    """Check every tool under a repository's `tools/`; return 0 when each keeps the rules."""

    root = Path(arguments[0]) if arguments else Path(".")
    folders = (
        sorted(path for path in (root / "tools").glob("*") if path.is_dir())
        if (root / "tools").is_dir()
        else []
    )

    if not folders:
        print("No tool yet.")

        return 0

    failing = 0

    for folder in folders:
        found = problems(folder)
        failing += bool(found)

        for problem in found:
            print(f"tools/{folder.name}: {problem}", file=sys.stderr)

    if failing:
        noun = "tool" if len(folders) == 1 else "tools"
        print(f"{failing} of {len(folders)} {noun} fail TRUST.md's rules.", file=sys.stderr)

        return 1

    if len(folders) == 1:
        print("1 tool says how far it is trusted and what it touches.")
    else:
        print(f"{len(folders)} tools say how far they are trusted and what they touch.")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
