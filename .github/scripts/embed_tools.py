"""Carry each tool's source in its definition, as `make tools` does (README.md).

    python .github/scripts/embed_tools.py [ROOT]

A tool's source is `tools/<name>/<name>.py`, where it is read and reviewed
as code. Its `tool.json` carries the same source in every process
implementation, so `azathoth tool import` takes the tool whole. This copies
each tool's source into its definition, and names every definition it
changed with its new digest. It leaves `trust.json` as it is: a changed
definition is reviewed again before its trust names the new digest.
"""

import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

PROCESS: Final = "process"
"""The runtime whose implementations carry a tool's source."""


def embedded(
    folder: Path,
) -> bool:
    """Copy a tool's source into its definition; return whether the definition changed."""

    beside = folder / f"{folder.name}.py"
    path = folder / "tool.json"

    if not beside.is_file() or not path.is_file():
        return False

    source = beside.read_text(encoding="utf-8")
    document = json.loads(path.read_text(encoding="utf-8"))
    changed = False

    for implementation in document.get("implementations", []):
        if implementation.get("runtime") == PROCESS and implementation.get("source") != source:
            implementation["source"] = source
            changed = True

    if changed:
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return changed


def main(
    arguments: Sequence[str],
) -> int:
    """Carry every tool's source in its definition; return 0 unless a definition is not JSON."""

    root = Path(arguments[0]) if arguments else Path(".")
    folders = sorted(path for path in (root / "tools").glob("*") if path.is_dir())
    changed = 0

    for folder in folders:
        try:
            if not embedded(folder):
                continue
        except json.JSONDecodeError as error:
            print(f"tools/{folder.name}: tool.json is not JSON: {error}.", file=sys.stderr)

            return 1

        changed += 1
        digest = hashlib.sha256((folder / "tool.json").read_bytes()).hexdigest()
        print(
            f"tools/{folder.name}: tool.json now carries {folder.name}.py; "
            f"its digest is sha256:{digest}."
        )

    if not changed:
        print("Every tool's definition carries its source.")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
