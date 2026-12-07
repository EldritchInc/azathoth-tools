"""Tests that the harness runs a tool as Azathoth runs it.

A tool's tool.json is read by Azathoth's own document model, and its process
implementation is run by Azathoth's own executor: its inputs as JSON on
stdin, its output as JSON on stdout, and only the platform's base variables
and those it grants itself in its environment.
"""

import json
import sys
from pathlib import Path

import pytest
from azathoth.tools import ToolExecutionError

from tests.harness import run

SHOWS = """\
import json
import os
import sys

inputs = json.load(sys.stdin)

if inputs.get("fail"):
    sys.stderr.write("asked to fail")
    sys.exit(2)

seen = sorted(name for name in os.environ if name.startswith("HARNESS_"))
json.dump({"inputs": inputs, "seen": seen}, sys.stdout)
"""
"""A tool that says what it was given, and which of the test's variables it sees."""


def shows(
    root: Path,
) -> Path:
    """Write the tool that shows what it sees, granted HARNESS_GRANTED; return its tool.json."""

    path = root / "tool.json"
    path.write_text(
        json.dumps(
            {
                "definition": {
                    "id": "c9000000-0000-4000-8000-000000000001",
                    "name": "shows",
                    "description": "Say what it was given, and what it sees.",
                    "version": "1.0.0",
                    "input_schema": {"json_schema": {"type": "object"}},
                    "output_schema": {"json_schema": {"type": "object"}},
                },
                "implementations": [
                    {
                        "id": "c9000000-0000-4000-8000-000000000011",
                        "tool_id": "c9000000-0000-4000-8000-000000000001",
                        "tool_version": "1.0.0",
                        "version": "1.0.0",
                        "runtime": "process",
                        "entrypoint": "run",
                        "source": SHOWS,
                        "command": [sys.executable],
                        "timeout_seconds": 30.0,
                        "environment": ["HARNESS_GRANTED"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    return path


def test_a_tool_is_given_its_inputs_and_only_what_it_grants_itself(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HARNESS_GRANTED", "yes")
    monkeypatch.setenv("HARNESS_WITHHELD", "no")

    assert run(shows(tmp_path), {"query": "azathoth"}) == {
        "inputs": {"query": "azathoth"},
        "seen": ["HARNESS_GRANTED"],
    }


def test_a_tool_that_fails_says_why(
    tmp_path: Path,
) -> None:
    with pytest.raises(ToolExecutionError) as raised:
        run(shows(tmp_path), {"fail": True})

    assert str(raised.value).endswith("exited with status 2: asked to fail")
