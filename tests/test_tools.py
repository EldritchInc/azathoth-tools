"""Tests that every tool here is one Azathoth imports, and runs in a process of its own."""

from pathlib import Path

from azathoth.tools import PROCESS_TOOL_RUNTIME, PYTHON_TOOL_RUNTIME, supported_tool_runtimes

from tests.harness import TOOLS, document


def definitions() -> list[Path]:
    """Return every tool's tool.json, in order."""

    return sorted(TOOLS.glob("*/tool.json"))


def test_every_tool_is_one_azathoth_imports_named_as_its_folder() -> None:
    for path in definitions():
        found = document(path)
        runtimes = {implementation.runtime for implementation in found.implementations}

        assert found.definition.name == path.parent.name, path
        assert runtimes <= set(supported_tool_runtimes()) - {PYTHON_TOOL_RUNTIME}, path


def test_every_tool_run_as_a_process_has_one_implementation_that_is() -> None:
    for path in definitions():
        processes = [
            implementation
            for implementation in document(path).implementations
            if implementation.runtime == PROCESS_TOOL_RUNTIME
        ]

        assert len(processes) <= 1, path
