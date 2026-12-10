"""Tests that the Pipeworx tools call Pipeworx as reviewed, and that what it answers can be cited.

Each tool's answer was recorded once, live, through Azathoth's own MCP client,
in `tests/fixtures/pipeworx/`: the arguments it was called with, the schema
digest it was served under, and the result. A replay server here lists each
tool under the schemas its definition pins and answers with that result, and
Azathoth's own MCP executor calls it, so these tests check the pin, the key and
the output exactly as a workflow step meets them, with no call to Pipeworx and
no credit spent.
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import mcp_types as types
import pytest
from azathoth.citations import CitationStatus, SegmentedText, verify_citation
from azathoth.context import Context
from azathoth.inputs import InMemoryContentStore
from azathoth.prompting import (
    CITATIONS_RESOURCE_KIND,
    CitationPolicy,
    ContextPromptStrategy,
    PromptInputBinding,
    PromptOutputFormat,
    PromptTemplate,
)
from azathoth.providers import ModelResponse, Prompt
from azathoth.strategies import StrategyMetadata
from azathoth.tools import (
    MCP_TOOL_RUNTIME,
    ProcessToolExecutor,
    ToolContentAccess,
    ToolExecutionError,
    ToolImplementation,
    ToolStrategy,
    mcp_schema_digest,
)
from azathoth.tools.mcp_document import MCP_TEXT_OUTPUT_SCHEMA
from azathoth.tools.mcp_execution import McpConnection, McpToolExecutor
from azathoth.workflows import (
    InMemoryRunJournalRepository,
    WorkflowCandidate,
    WorkflowCandidateStep,
    WorkflowConstantValue,
    WorkflowInputBinding,
    WorkflowMetadata,
    WorkflowRetryPolicy,
    WorkflowRunner,
    WorkflowStepStatus,
    WorkflowValueBinding,
    WorkflowValueReference,
    journaled_extractions,
    journaled_initial_context,
)
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from pydantic import JsonValue

from tests.harness import TOOLS, document, run

URL: Final = "https://gateway.pipeworx.io/pipeworx-catalog/mcp"
"""The Pipeworx catalog pack every tool calls. The gateway's root lists every
tool Pipeworx serves, more than Azathoth 1.7.2 reads in one listing."""

KEY: Final = "PIPEWORX_API_KEY"

FIXTURES: Final = Path(__file__).parent / "fixtures" / "pipeworx"

TOOLS_CALLED: Final = ("company_facts", "entity_profile", "recent_changes")


def definition_of(
    tool: str,
) -> Path:
    """Return the tool.json of the tool here that calls one Pipeworx tool."""

    return TOOLS / f"pipeworx_{tool}" / "tool.json"


def implementation_of(
    tool: str,
) -> ToolImplementation:
    """Return the one implementation of the tool here that calls one Pipeworx tool."""

    (implementation,) = document(definition_of(tool)).implementations

    return implementation


def recorded(
    tool: str,
) -> dict[str, Any]:
    """Return what Pipeworx answered when the tool was called live."""

    found: dict[str, Any] = json.loads((FIXTURES / f"{tool}.json").read_text(encoding="utf-8"))

    return found


def listed_schemas(
    tool: str,
    *,
    drift: bool = False,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Return a tool's input and output schemas as Pipeworx lists them.

    Pipeworx lists no output schema. `azathoth tool from-mcp` then gives the
    definition Azathoth's schema of a text answer, and pins the tool to
    having none, so a definition carrying that schema was listed with none.
    """

    definition = document(definition_of(tool)).definition
    input_schema: dict[str, Any] = dict(definition.input_schema.json_schema)
    carried = dict(definition.output_schema.json_schema)
    output_schema = None if carried == MCP_TEXT_OUTPUT_SCHEMA else carried

    if drift:
        properties = {**input_schema["properties"], "window": {"type": "string"}}
        input_schema = {**input_schema, "properties": properties}

    return input_schema, output_schema


def replay_server(
    tool: str,
    *,
    drift: bool = False,
) -> Server[Any]:
    """Return a server that serves one Pipeworx tool, and answers as Pipeworx did.

    It answers only the arguments the tool was recorded with, so a test that
    calls it otherwise fails rather than being answered for another call.
    """

    answer = recorded(tool)
    input_schema, output_schema = listed_schemas(tool, drift=drift)
    result = answer["result"]

    async def list_tools(
        context: ServerRequestContext[Any],
        params: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=tool,
                    description="Replayed.",
                    input_schema=input_schema,
                    output_schema=output_schema,
                )
            ]
        )

    async def call_tool(
        context: ServerRequestContext[Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        if params.name != tool or dict(params.arguments or {}) != answer["arguments"]:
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

    return Server("pipeworx-replay", on_list_tools=list_tools, on_call_tool=call_tool)


def call(
    tool: str,
    *,
    server: Server[Any] | None = None,
    environ: dict[str, str] | None = None,
) -> dict[str, JsonValue]:
    """Call a Pipeworx tool here as a step would, against its replay server; return its output."""

    target = replay_server(tool) if server is None else server
    seen: list[McpConnection] = []

    def connect(
        connection: McpConnection,
    ) -> Server[Any]:
        seen.append(connection)

        return target

    executor = McpToolExecutor(
        connect=connect, environ={KEY: "test-key"} if environ is None else environ
    )
    output = asyncio.run(
        executor.execute(implementation_of(tool), dict(recorded(tool)["arguments"]))
    )

    assert [dict(each.headers).get("Authorization") for each in seen] == ["Bearer test-key"]

    return output


def source_of(
    output: dict[str, JsonValue],
) -> JsonValue:
    """Return what a workflow gives segment_json of a tool's output.

    A tool answering in text gives its text, the JSON it holds; one answering
    with structured content gives that.
    """

    text = output.get("text")

    return text if set(output) == {"text"} and isinstance(text, str) else output


def segmented(
    output: dict[str, JsonValue],
) -> SegmentedText:
    """Return a tool's output divided by segment_json, as a workflow divides it."""

    return SegmentedText.model_validate(
        run("segment_json", {"source": source_of(output)})["extraction"]
    )


def segment_holding(
    extraction: SegmentedText,
    line: str,
) -> str:
    """Return the ID of the one segment whose text is exactly this line."""

    (found,) = [each.id for each in extraction.segments if extraction.segment_text(each) == line]

    return found


# What each tool calls


@pytest.mark.parametrize("tool", TOOLS_CALLED)
def test_each_tool_calls_pipeworx_with_its_key_named_and_a_timeout(
    tool: str,
) -> None:
    implementation = implementation_of(tool)
    binding = implementation.mcp

    assert implementation.runtime == MCP_TOOL_RUNTIME
    assert binding is not None
    assert binding.server.url == URL
    assert binding.tool == tool
    assert binding.credentials.authorization == KEY
    assert implementation.timeout_seconds == 60.0
    assert implementation.environment == ()


@pytest.mark.parametrize("tool", TOOLS_CALLED)
def test_each_pin_is_the_digest_of_the_schemas_its_definition_carries(
    tool: str,
) -> None:
    binding = implementation_of(tool).mcp
    input_schema, output_schema = listed_schemas(tool)

    assert binding is not None
    assert binding.schema_digest == mcp_schema_digest(input_schema, output_schema)


@pytest.mark.parametrize("tool", TOOLS_CALLED)
def test_each_answer_was_recorded_live_from_the_tool_as_pinned(
    tool: str,
) -> None:
    answer = recorded(tool)
    binding = implementation_of(tool).mcp

    assert binding is not None
    assert answer["url"] == URL
    assert answer["tool"] == tool
    assert answer["pinned_digest"] == answer["served_digest"] == binding.schema_digest
    assert answer["result"]["is_error"] is False


@pytest.mark.parametrize("tool", TOOLS_CALLED)
def test_pipeworx_lists_no_output_schema_and_the_pin_says_so(
    tool: str,
) -> None:
    _, output_schema = listed_schemas(tool)

    assert output_schema is None


@pytest.mark.parametrize("tool", TOOLS_CALLED)
def test_a_key_is_named_once_by_its_variable_and_never_written(
    tool: str,
) -> None:
    definition = definition_of(tool).read_text(encoding="utf-8")
    answer = (FIXTURES / f"{tool}.json").read_text(encoding="utf-8")

    assert definition.count(KEY) == 1
    assert KEY not in answer
    assert "Bearer" not in definition + answer
    assert "test-key" not in json.dumps(call(tool))


# Calling each as a step does


def test_company_facts_gives_a_step_its_facts_as_an_object() -> None:
    output = call("company_facts")
    fact = output["fact"]

    assert isinstance(fact, dict)
    assert fact["value"] == 478834000000
    assert output == json.loads(recorded("company_facts")["result"]["content"][0]["text"])


@pytest.mark.parametrize("tool", ["entity_profile", "recent_changes"])
def test_a_tool_answering_in_text_gives_a_step_its_text(
    tool: str,
) -> None:
    output = call(tool)

    assert set(output) == {"text"}
    assert output["text"] == recorded(tool)["result"]["content"][0]["text"]


def test_a_tool_pipeworx_changed_is_not_called() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        call("recent_changes", server=replay_server("recent_changes", drift=True))

    assert "no longer matches its pinned schemas" in str(raised.value)


def test_a_tool_is_not_called_without_its_key() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        call("company_facts", environ={})

    assert KEY in str(raised.value)
    assert "not set" in str(raised.value)


# Citing what each answered


def test_a_fact_is_cited_by_its_value_and_the_filing_it_came_from() -> None:
    extraction = segmented(call("company_facts"))

    for line, quote in (
        ("fact.value: 478834000000", "478834000000"),
        ("fact.source.accession: 0000320193-26-000026", "0000320193-26-000026"),
        ("fact.source.form: 10-K", "10-K"),
        ("entity.name: Apple Inc.", "Apple Inc."),
    ):
        check = verify_citation(
            extraction, segment_id=segment_holding(extraction, line), quote=quote
        )

        assert check.status == CitationStatus.VERIFIED, line


def test_a_fact_divides_the_same_as_an_object_or_as_its_text() -> None:
    text = recorded("company_facts")["result"]["content"][0]["text"]

    assert segmented(call("company_facts")).text == segmented({"text": text}).text


def test_a_profile_is_cited_by_its_pipeworx_uris() -> None:
    extraction = segmented(call("entity_profile"))
    line = "resources.edgar_filings: pipeworx://edgar/company/0000320193/filings"

    check = verify_citation(
        extraction,
        segment_id=segment_holding(extraction, line),
        quote="pipeworx://edgar/company/0000320193/filings",
    )

    assert check.status == CitationStatus.VERIFIED


def test_a_change_feed_says_which_sources_answered_and_which_failed() -> None:
    extraction = segmented(call("recent_changes"))
    lines = {extraction.segment_text(each) for each in extraction.segments}

    assert "since_date: 2026-11-09" in lines
    assert "sources_failed[0]: gdelt" in lines


def test_a_quote_the_answer_does_not_hold_is_not_verified() -> None:
    extraction = segmented(call("company_facts"))

    check = verify_citation(
        extraction,
        segment_id=segment_holding(extraction, "fact.value: 478834000000"),
        quote="500000000000",
    )

    assert check.status == CitationStatus.QUOTE_NOT_FOUND


# Citing what each answered, as a workflow does


SEGMENT_STEP: Final = UUID("d5000000-0000-4000-8000-000000000001")

CITED_STEP: Final = UUID("d5000000-0000-4000-8000-000000000002")


class Citing:
    """A model that answers with one claim, citing one segment of the answer it was shown."""

    def __init__(
        self,
        segment: str,
        quote: str,
    ) -> None:
        self._reply = {
            "claim": quote,
            "citation": {"source": "answer", "segment": segment, "quote": quote},
        }

    async def complete(
        self,
        prompt: Prompt,
    ) -> ModelResponse:
        """Answer with the claim and its citation."""

        return ModelResponse(
            text=json.dumps(self._reply),
            provider="test",
            model="citing",
            prompt_tokens=1,
            completion_tokens=1,
            total_tokens=2,
            latency_ms=0,
            estimated_cost_usd=0.0,
        )


def segment_json_step(
    source: JsonValue,
) -> WorkflowCandidateStep:
    """Return a step running this repository's segment_json over a tool's answer."""

    loaded = document(TOOLS / "segment_json" / "tool.json")
    (implementation,) = loaded.implementations

    return WorkflowCandidateStep(
        id=SEGMENT_STEP,
        strategy=ToolStrategy(
            metadata=StrategyMetadata(
                id=loaded.definition.id,
                name=loaded.definition.name,
                description=loaded.definition.description,
                version=loaded.definition.version,
            ),
            implementation=implementation,
            executor=ProcessToolExecutor(),
        ),
        inputs=(WorkflowInputBinding(name="source", source=WorkflowConstantValue(value=source)),),
        outputs=(WorkflowValueBinding(name="answer", path=("extraction",)),),
    )


def cite(
    tool: str,
    segment: str,
    quote: str,
) -> tuple[dict[str, Any], InMemoryContentStore, list[str]]:
    """Divide a tool's recorded answer, then cite it; return the check, store and citations kept."""

    journal = InMemoryRunJournalRepository()
    store = InMemoryContentStore()
    candidate = WorkflowCandidate(
        metadata=WorkflowMetadata(
            id=UUID("d5000000-0000-4000-8000-000000000003"),
            name="Cite a Pipeworx answer",
            description="Divide a Pipeworx answer into segments, then cite one.",
            version="1.0.0",
        ),
        steps=(
            segment_json_step(source_of(call(tool))),
            WorkflowCandidateStep(
                id=CITED_STEP,
                strategy=ContextPromptStrategy(
                    metadata=StrategyMetadata(
                        id=UUID("d5000000-0000-4000-8000-000000000004"),
                        name="claim",
                        description="Make one claim from the answer, citing it.",
                        version="1.0.0",
                    ),
                    template=PromptTemplate(
                        text="{answer}\n\nMake one claim, citing the segment that says it.",
                        bindings=(PromptInputBinding(variable_name="answer", input_name="answer"),),
                    ),
                    language_model=Citing(segment, quote),
                    output_format=PromptOutputFormat.JSON,
                    citations=CitationPolicy(on_unverified="keep"),
                ),
                depends_on=(SEGMENT_STEP,),
                inputs=(
                    WorkflowInputBinding(
                        name="answer",
                        source=WorkflowValueReference(producer_step_id=SEGMENT_STEP, name="answer"),
                    ),
                ),
                outputs=(WorkflowValueBinding(name="claim"),),
                retry_policy=WorkflowRetryPolicy(max_attempts=1, initial_delay_seconds=0.0),
            ),
        ),
    )
    runner = WorkflowRunner(
        journal=journal,
        content=ToolContentAccess(
            store=store,
            initial_context=lambda run_id: journaled_initial_context(journal, run_id),
            kept_extractions=lambda run_id: journaled_extractions(journal, run_id),
        ),
    )
    result = asyncio.run(runner.run_recording_failures(candidate, Context()))
    cited = result.steps[1]
    execution = cited.execution

    assert cited.status is WorkflowStepStatus.EXECUTED, cited
    assert execution is not None

    output = execution.output

    assert isinstance(output, dict)

    check = output["citation"]

    assert isinstance(check, dict)

    kept = [
        resource.identifier
        for resource in execution.resources
        if resource.kind == CITATIONS_RESOURCE_KIND
    ]

    return check, store, kept


CITED: Final = (
    ("company_facts", "fact.value: 478834000000", "478834000000"),
    ("company_facts", "fact.source.accession: 0000320193-26-000026", "0000320193-26-000026"),
    (
        "entity_profile",
        "resources.edgar_filings: pipeworx://edgar/company/0000320193/filings",
        "pipeworx://edgar/company/0000320193/filings",
    ),
    ("recent_changes", "since_date: 2026-11-09", "2026-11-09"),
)
"""Claims a model might make from each recorded answer: the segment it cites, and its quote."""


@pytest.mark.parametrize(("tool", "line", "quote"), CITED)
def test_azathoth_checks_a_citation_of_each_answer_and_keeps_it(
    tool: str,
    line: str,
    quote: str,
) -> None:
    segment = segment_holding(segmented(call(tool)), line)

    check, store, kept = cite(tool, segment, quote)

    assert check["status"] == "verified"
    assert check["anchor"]["selectors"][0]["exact"] == quote
    assert len(kept) == 1
    assert store.contains(kept[0])


def test_azathoth_keeps_a_wrong_figure_as_unverified() -> None:
    segment = segment_holding(segmented(call("company_facts")), "fact.value: 478834000000")

    check, _, _ = cite("company_facts", segment, "500000000000")

    assert check["status"] == "quote_not_found"
