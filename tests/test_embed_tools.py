"""Tests that `make tools` carries each tool's source in its definition.

Each test lays out a throwaway repository and runs the script over it, as
`make tools` runs it over this one. The source is copied into every process
implementation of the tool's tool.json; trust.json is left as it was, so the
new digest is reviewed before the tool keeps its tier.
"""

import json
import subprocess
import sys
from pathlib import Path

from tests.test_trust import SOURCE, check, implementation, sourced

EMBED = Path(__file__).parents[1] / ".github" / "scripts" / "embed_tools.py"


def embed(
    root: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the script over a repository."""

    return subprocess.run(
        (sys.executable, str(EMBED), str(root)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_a_changed_source_is_carried_into_every_process_implementation(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation(1, source="old\n"), implementation(2, source="older\n")])
    folder = tmp_path / "tools" / "sql_query"
    trust = (folder / "trust.json").read_text(encoding="utf-8")

    embedded = embed(tmp_path)

    written = (folder / "tool.json").read_text(encoding="utf-8")
    implementations = json.loads(written)["implementations"]
    digest = check(tmp_path).stderr.splitlines()[0].rsplit(" ", 1)[1].rstrip(".")

    assert embedded.returncode == 0, embedded.stderr
    assert [each["source"] for each in implementations] == [SOURCE, SOURCE]
    assert written.endswith("}\n")
    assert embedded.stdout == (
        f"tools/sql_query: tool.json now carries sql_query.py; its digest is {digest}.\n"
    )
    assert (folder / "trust.json").read_text(encoding="utf-8") == trust


def test_a_definition_already_carrying_its_source_is_left_as_it_is(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation()])
    definition = tmp_path / "tools" / "sql_query" / "tool.json"
    before = definition.read_bytes()

    embedded = embed(tmp_path)

    assert embedded.stdout == "Every tool's definition carries its source.\n"
    assert definition.read_bytes() == before


def test_a_tool_that_runs_no_source_is_left_as_it_is(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation(runtime="workflow", source=None)], beside=None)
    definition = tmp_path / "tools" / "sql_query" / "tool.json"
    before = definition.read_bytes()

    assert embed(tmp_path).returncode == 0
    assert definition.read_bytes() == before


def test_a_definition_that_is_not_json_is_named_and_fails(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation()])
    (tmp_path / "tools" / "sql_query" / "tool.json").write_text("{", encoding="utf-8")

    embedded = embed(tmp_path)

    assert embedded.returncode == 1
    assert embedded.stderr.startswith("tools/sql_query: tool.json is not JSON:")
