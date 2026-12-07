"""Tests that every tool here is one Azathoth imports, runs in a process of its own, and is listed.

Each tool's README names every input and output its definition declares,
and shows a step that calls it; the repository's README lists every tool.
"""

import re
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


def test_every_tools_readme_names_its_inputs_and_outputs_and_a_step_calling_it() -> None:
    for path in definitions():
        definition = document(path).definition
        readme = (path.parent / "README.md").read_text(encoding="utf-8")
        named = set(re.findall(r"`([a-z_]+)`", readme))

        for schema in (definition.input_schema.json_schema, definition.output_schema.json_schema):
            properties = schema.get("properties", {})

            assert isinstance(properties, dict)
            assert set(properties) <= named, (path, set(properties) - named)

        assert readme.startswith(f"# {definition.name}\n"), path
        assert f'"requirement": {{"name": "{definition.name}"' in readme, path


def test_the_repositorys_readme_lists_every_tool() -> None:
    readme = (TOOLS.parent / "README.md").read_text(encoding="utf-8")

    for path in definitions():
        assert f"| [`{path.parent.name}`](tools/{path.parent.name}/README.md) |" in readme, path
