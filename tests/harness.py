"""Run a tool as Azathoth runs it.

A tool's tool.json is read by Azathoth's own document model, and its process
implementation is run by Azathoth's own executor: its inputs as JSON on
stdin, its output as JSON on stdout, and only the platform's base variables
and those it grants itself in its environment. A tool that passes its tests
here needs nothing it does not ask for.
"""

import asyncio
from collections.abc import Mapping
from pathlib import Path

from azathoth.tools import (
    PROCESS_TOOL_RUNTIME,
    ProcessToolExecutor,
    ToolDocument,
    decode_tool_document,
)
from pydantic import JsonValue

ROOT = Path(__file__).parents[1]

TOOLS = ROOT / "tools"


def document(
    path: Path,
) -> ToolDocument:
    """Return a tool's definition, as `azathoth tool import` reads it."""

    return decode_tool_document(path.read_text(encoding="utf-8"))


def run(
    tool: str | Path,
    inputs: Mapping[str, JsonValue],
) -> dict[str, JsonValue]:
    """Run a tool, named or by its tool.json, with these inputs; return its output.

    Raises:
        ToolExecutionError: The tool failed, as Azathoth would report it.
    """

    path = TOOLS / tool / "tool.json" if isinstance(tool, str) else tool
    (implementation,) = [
        each for each in document(path).implementations if each.runtime == PROCESS_TOOL_RUNTIME
    ]

    return asyncio.run(ProcessToolExecutor().execute(implementation, dict(inputs)))
