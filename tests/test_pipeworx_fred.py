"""Tests that pipeworx_fred_get_series calls Pipeworx's FRED pack as reviewed, with no FRED key.

Pipeworx lists `fred_get_series` with a required `_apiKey`, a FRED API key, among
its inputs. A key given as a tool input would be written into a workflow or into
every run's records, so the definition here takes no such input, and accepts
nothing it does not name. Pipeworx's gateway supplies FRED's key itself to a
caller holding a Pipeworx key: the answer in `tests/fixtures/pipeworx/` was
recorded live, through Azathoth's own MCP client, with no `_apiKey` given.

The pin is the digest of what Pipeworx lists, `_apiKey` and all, recorded beside
the answer as the listing it was served. A replay server here lists exactly that,
and answers as Pipeworx did, and Azathoth's own MCP executor calls it.

Version 1.0.1 is pinned to what Pipeworx has listed since December 14, 2026,
when it added `value_numeric` to each observation and Azathoth stopped every
step bound to 1.0.0. Its answer was recorded again, under the new pin.
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Final

import mcp_types as types
import pytest
from azathoth.citations import CitationStatus, SegmentedText, verify_citation
from azathoth.tools import (
    MCP_TOOL_RUNTIME,
    ToolExecutionError,
    ToolImplementation,
    mcp_schema_digest,
)
from azathoth.tools.mcp_execution import McpConnection, McpToolExecutor
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from pydantic import JsonValue

from tests.harness import TOOLS, document, run

URL: Final = "https://gateway.pipeworx.io/fred/mcp"
"""Pipeworx's FRED pack, a gateway path of its own beside the catalog pack."""

TOOL: Final = "fred_get_series"

KEY: Final = "PIPEWORX_API_KEY"

FRED_KEY: Final = "_apiKey"
"""The input Pipeworx lists for a FRED API key, which no call here ever gives."""

FOLDER: Final = TOOLS / "pipeworx_fred_get_series"

FIXTURES: Final = Path(__file__).parent / "fixtures" / "pipeworx"


def implementation() -> ToolImplementation:
    """Return the tool's one implementation."""

    (found,) = document(FOLDER / "tool.json").implementations

    return found


def definition_schema() -> dict[str, Any]:
    """Return the input schema the tool's definition accepts."""

    found: dict[str, Any] = dict(document(FOLDER / "tool.json").definition.input_schema.json_schema)

    return found


def listed() -> dict[str, Any]:
    """Return the schemas Pipeworx lists the tool under, recorded beside its answer."""

    found: dict[str, Any] = json.loads(
        (FIXTURES / f"{TOOL}.listed.json").read_text(encoding="utf-8")
    )

    return found


def recorded() -> dict[str, Any]:
    """Return what Pipeworx answered when the tool was called live."""

    found: dict[str, Any] = json.loads((FIXTURES / f"{TOOL}.json").read_text(encoding="utf-8"))

    return found


def replay_server(
    *,
    drift: bool = False,
) -> Server[Any]:
    """Return a server listing the tool as Pipeworx lists it, and answering as it did.

    It answers only the arguments the tool was recorded with, so a call
    given anything else, a FRED key among them, fails.
    """

    answer = recorded()
    schemas = listed()
    input_schema: dict[str, Any] = schemas["input_schema"]
    result = answer["result"]

    if drift:
        properties = {**input_schema["properties"], "window": {"type": "string"}}
        input_schema = {**input_schema, "properties": properties}

    async def list_tools(
        context: ServerRequestContext[Any],
        params: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=TOOL,
                    description="Replayed.",
                    input_schema=input_schema,
                    output_schema=schemas["output_schema"],
                )
            ]
        )

    async def call_tool(
        context: ServerRequestContext[Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        if params.name != TOOL or dict(params.arguments or {}) != answer["arguments"]:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text="Not the recorded call.")],
                is_error=True,
            )

        return types.CallToolResult(
            content=[
                types.TextContent(type="text", text=block["text"]) for block in result["content"]
            ],
            structured_content=result["structured_content"],
            is_error=result["is_error"],
        )

    return Server("pipeworx-fred-replay", on_list_tools=list_tools, on_call_tool=call_tool)


def call(
    *,
    server: Server[Any] | None = None,
    environ: dict[str, str] | None = None,
) -> dict[str, JsonValue]:
    """Call the tool as a step would, against its replay server; return its output."""

    target = replay_server() if server is None else server
    seen: list[McpConnection] = []

    def connect(
        connection: McpConnection,
    ) -> Server[Any]:
        seen.append(connection)

        return target

    executor = McpToolExecutor(
        connect=connect, environ={KEY: "test-key"} if environ is None else environ
    )
    output = asyncio.run(executor.execute(implementation(), dict(recorded()["arguments"])))

    assert [dict(each.headers).get("Authorization") for each in seen] == ["Bearer test-key"]

    return output


def segmented() -> SegmentedText:
    """Return the tool's output divided by segment_json, as a workflow divides it."""

    return SegmentedText.model_validate(run("segment_json", {"source": call()})["extraction"])


def segment_holding(
    extraction: SegmentedText,
    line: str,
) -> str:
    """Return the ID of the one segment whose text is exactly this line."""

    (found,) = [each.id for each in extraction.segments if extraction.segment_text(each) == line]

    return found


# What it calls


def test_it_is_version_1_0_1_of_the_same_tool_with_an_implementation_of_its_own() -> None:
    tool = document(FOLDER / "tool.json")
    found = implementation()

    assert str(tool.definition.id) == "3403f4d9-db6d-595d-b139-c3236ea05767"
    assert str(found.tool_id) == "3403f4d9-db6d-595d-b139-c3236ea05767"
    assert str(found.id) == "14b87ba6-41bd-5439-9716-4ad0dbbecfac"
    assert str(found.id) != "9b98a887-38c4-574c-a6c6-55c9c0a090df", "1.0.0's implementation"
    assert (tool.definition.version, found.tool_version, found.version) == (
        "1.0.1",
        "1.0.1",
        "1.0.1",
    )


def test_it_calls_pipeworx_fred_pack_with_its_key_named_and_a_timeout() -> None:
    found = implementation()
    binding = found.mcp

    assert found.runtime == MCP_TOOL_RUNTIME
    assert binding is not None
    assert binding.server.url == URL
    assert binding.tool == TOOL
    assert binding.credentials.authorization == KEY
    assert found.timeout_seconds == 60.0
    assert found.environment == ()


def test_its_pin_is_the_digest_of_what_pipeworx_lists() -> None:
    binding = implementation().mcp
    schemas = listed()

    assert binding is not None
    assert binding.schema_digest == mcp_schema_digest(
        schemas["input_schema"], schemas["output_schema"]
    )


def test_pipeworx_lists_value_numeric_as_an_optional_twin_of_each_value() -> None:
    observation = listed()["output_schema"]["properties"]["observations"]["items"]

    assert observation["properties"]["value_numeric"]["type"] == ["number", "null"]
    assert observation["required"] == ["date", "value"]


def test_pipeworx_lists_a_fred_key_as_a_required_input() -> None:
    input_schema = listed()["input_schema"]

    assert FRED_KEY in input_schema["properties"]
    assert FRED_KEY in input_schema["required"]


def test_its_definition_takes_no_fred_key_and_nothing_it_does_not_name() -> None:
    accepted = definition_schema()
    served = listed()["input_schema"]

    assert FRED_KEY not in accepted["properties"]
    assert accepted["required"] == ["series_id"]
    assert accepted["additionalProperties"] is False
    assert accepted["properties"] == {
        name: schema for name, schema in served["properties"].items() if name != FRED_KEY
    }


def test_its_definition_carries_the_output_schema_pipeworx_lists() -> None:
    carried = dict(document(FOLDER / "tool.json").definition.output_schema.json_schema)

    assert carried == listed()["output_schema"]


def test_its_answer_was_recorded_live_as_pinned_with_no_fred_key() -> None:
    answer = recorded()
    binding = implementation().mcp

    assert binding is not None
    assert answer["url"] == URL
    assert answer["tool"] == TOOL
    assert answer["arguments"] == {"series_id": "CPIAUCSL", "limit": 15}
    assert FRED_KEY not in answer["arguments"]
    assert answer["pinned_digest"] == answer["served_digest"] == binding.schema_digest
    assert answer["result"]["is_error"] is False


def test_a_key_is_named_once_by_its_variable_and_never_written() -> None:
    definition = (FOLDER / "tool.json").read_text(encoding="utf-8")
    answer = (FIXTURES / f"{TOOL}.json").read_text(encoding="utf-8")

    assert definition.count(KEY) == 1
    assert FRED_KEY not in definition
    assert KEY not in answer
    assert "Bearer" not in definition + answer
    assert "test-key" not in json.dumps(call())


# Calling it as a step does


def test_it_gives_a_step_the_series_as_an_object_with_its_units_and_frequency() -> None:
    output = call()

    assert output == recorded()["result"]["structured_content"]
    assert output["series_id"] == "CPIAUCSL"
    assert output["units"] == "Index 1982-1984=100"
    assert output["frequency"] == "Monthly"
    assert output["observation_order"] == "newest_first"
    assert output["returned"] == 15
    assert output["truncated"] is True


def test_a_month_fred_has_no_value_for_is_null_never_a_zero() -> None:
    observations = call()["observations"]

    assert isinstance(observations, list)
    assert {"date": "2025-10-01", "value": None, "value_numeric": None} in observations
    assert {"date": "2026-11-01", "value": "337.196", "value_numeric": 337.196} in observations


def test_each_value_numeric_is_its_value_as_a_number_or_null_with_it() -> None:
    observations = call()["observations"]

    assert isinstance(observations, list)
    assert len(observations) == 15

    for observation in observations:
        assert isinstance(observation, dict)

        value = observation["value"]
        numeric = observation["value_numeric"]

        if value is None:
            assert numeric is None, observation
        else:
            assert isinstance(value, str)
            assert numeric == float(value), observation


def test_a_tool_pipeworx_changed_is_not_called() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        call(server=replay_server(drift=True))

    assert "no longer matches its pinned schemas" in str(raised.value)


def test_it_is_not_called_without_its_key() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        call(environ={})

    assert KEY in str(raised.value)
    assert "not set" in str(raised.value)


# Citing what it answered


def test_a_value_is_cited_by_its_date_and_the_series_by_its_units() -> None:
    extraction = segmented()

    for line, quote in (
        ("observations[0].date: 2026-11-01", "2026-11-01"),
        ("observations[0].value: 337.196", "337.196"),
        ("observations[0].value_numeric: 337.196", "337.196"),
        ("units: Index 1982-1984=100", "Index 1982-1984=100"),
        ("series_id: CPIAUCSL", "CPIAUCSL"),
    ):
        check = verify_citation(
            extraction, segment_id=segment_holding(extraction, line), quote=quote
        )

        assert check.status == CitationStatus.VERIFIED, line


def test_a_value_quoted_for_a_month_fred_has_none_for_is_not_verified() -> None:
    extraction = segmented()

    check = verify_citation(
        extraction,
        segment_id=segment_holding(extraction, "observations[13].value: null"),
        quote="324.8",
    )

    assert check.status == CitationStatus.QUOTE_NOT_FOUND
