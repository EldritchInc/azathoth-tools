"""Tests that segment_json divides a JSON value into segments a citation can name.

Each test runs the tool as Azathoth runs it, and reads what it returns as
Azathoth's own segmented text, so a citation Azathoth checks against one of
its segments is checked against exactly what these tests see. The last run
it through Azathoth's own tool strategy, with a content store, as a workflow
step does, so Azathoth keeps the value and its extraction (ADR 0168).
"""

import asyncio
import hashlib
import json
from uuid import UUID

import pytest
from azathoth.citations import (
    CitationStatus,
    ExtractionHandle,
    SegmentedText,
    extraction_handle_from_value,
    verify_citation,
)
from azathoth.context import (
    Context,
    ContextEvent,
    LineageRun,
    LineageStep,
    StepLineage,
    running_step,
)
from azathoth.inputs import InMemoryContentStore
from azathoth.strategies import StrategyMetadata, StrategyOutcome
from azathoth.tools import (
    EXTRACTION_RESOURCE_KIND,
    ProcessToolExecutor,
    ToolContentAccess,
    ToolExecutionError,
    ToolStrategy,
    providing_tool_content,
)
from pydantic import JsonValue

from tests.harness import TOOLS, document, run

FILING: dict[str, JsonValue] = {
    "company": {"name": "Acme Corporation", "cik": "0000123456"},
    "revenue_usd": 1250000000,
    "restated": False,
    "auditor": None,
    "filings": [
        {"form": "10-K", "accession": "0000950170-24-012345"},
        {"form": "10-Q", "accession": "0000950170-24-067890"},
    ],
    "fiscal year": 2024,
    "source": "pipeworx://edgar/company/0000123456",
}

LEAVES = (
    "auditor: null",
    "company.cik: 0000123456",
    "company.name: Acme Corporation",
    "filings[0].accession: 0000950170-24-012345",
    "filings[0].form: 10-K",
    "filings[1].accession: 0000950170-24-067890",
    "filings[1].form: 10-Q",
    '["fiscal year"]: 2024',
    "restated: false",
    "revenue_usd: 1250000000",
    "source: pipeworx://edgar/company/0000123456",
)


def divide(
    **inputs: JsonValue,
) -> dict[str, JsonValue]:
    """Run segment_json with these inputs; return its output."""

    return run("segment_json", inputs)


def extraction_of(
    output: dict[str, JsonValue],
) -> SegmentedText:
    """Return the tool's extraction, as Azathoth reads it."""

    return SegmentedText.model_validate(output["extraction"])


def texts(
    output: dict[str, JsonValue],
) -> list[str]:
    """Return the text of each segment the tool made, in order."""

    extraction = extraction_of(output)

    return [extraction.text[each.start : each.end] for each in extraction.segments]


def canonical_digest(
    value: JsonValue,
) -> str:
    """Return the SHA-256 of a value written as canonical JSON."""

    written = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    return hashlib.sha256(written.encode("utf-8")).hexdigest()


# A value


def test_each_leaf_is_one_segment_named_by_its_path_in_sorted_order() -> None:
    output = divide(source=FILING)
    extraction = extraction_of(output)

    assert texts(output) == list(LEAVES)
    assert [each.id for each in extraction.segments] == [f"s{n}" for n in range(1, 12)]
    assert extraction.text == "\n\n".join(LEAVES)
    assert output["count"] == len(LEAVES)


def test_the_extraction_names_the_tool_its_version_and_what_it_divided() -> None:
    output = divide(source=FILING)
    extraction = extraction_of(output)

    assert (extraction.tool, extraction.version) == ("segment_json", "1.1.0")
    assert extraction.media_type == "application/json"
    assert output["digest"] == extraction.source_digest == canonical_digest(FILING)


def test_the_same_value_is_divided_the_same_way_whatever_order_its_keys_came_in() -> None:
    reordered = dict(reversed(list(FILING.items())))

    assert divide(source=reordered) == divide(source=FILING)


def test_a_string_is_written_as_it_is_and_every_other_leaf_as_json() -> None:
    output = divide(
        source={
            "quoted": 'She said "yes"',
            "ratio": 0.25,
            "big": 1e21,
            "flags": [True, False, None],
            "nothing": {},
            "none": [],
        }
    )

    assert texts(output) == [
        "big: 1e+21",
        "flags[0]: true",
        "flags[1]: false",
        "flags[2]: null",
        "none: []",
        "nothing: {}",
        'quoted: She said "yes"',
        "ratio: 0.25",
    ]


def test_a_key_that_is_not_an_identifier_is_written_in_brackets() -> None:
    output = divide(source={"a.b": 1, "": 2, "名前": 3, "_ok9": 4, "9lives": 5})

    assert texts(output) == ['[""]: 2', '["9lives"]: 5', "_ok9: 4", '["a.b"]: 1', '["名前"]: 3']


def test_a_leaf_at_the_root_is_its_value_alone() -> None:
    assert texts(divide(source='"hello"')) == ["hello"]
    assert texts(divide(source=42)) == ["42"]
    assert texts(divide(source=None)) == ["null"]
    assert texts(divide(source={})) == ["{}"]
    assert texts(divide(source=[])) == ["[]"]
    assert texts(divide(source=[["a"]])) == ["[0][0]: a"]


def test_an_empty_string_at_the_root_is_written_so_no_segment_is_empty() -> None:
    assert texts(divide(source='""')) == ['""']


def test_the_text_is_in_nfc_and_every_segment_lies_where_it_says() -> None:
    output = divide(source={"cafe": "Café", "list": ["é", "plain"]})
    extraction = extraction_of(output)

    assert texts(output) == ["cafe: Café", "list[0]: é", "list[1]: plain"]

    for previous, current in zip(extraction.segments, extraction.segments[1:], strict=False):
        assert extraction.text[previous.end : current.start] == "\n\n"


def test_a_deeply_nested_value_is_divided_without_recursing() -> None:
    value: JsonValue = "bottom"

    for _ in range(400):
        value = [value]

    assert texts(divide(source=value)) == ["[0]" * 400 + ": bottom"]


# A string holding JSON


def test_a_string_is_divided_as_the_json_it_holds_and_digested_as_given() -> None:
    text = json.dumps(FILING, indent=2)
    output = divide(source=text)

    assert texts(output) == list(LEAVES)
    assert output["digest"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert extraction_of(output).source_digest == output["digest"]


def test_a_string_nested_too_deeply_to_read_fails_with_status_2() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        divide(source="[" * 200000 + "]" * 200000)

    assert str(raised.value).endswith(
        "exited with status 2: segment_json found 'source' nested too deeply to read."
    )


# Citing a segment


def test_a_quote_copied_from_a_segment_verifies_against_it() -> None:
    extraction = extraction_of(divide(source=FILING))

    check = verify_citation(extraction, segment_id="s3", quote="Acme Corporation")

    assert check.status == CitationStatus.VERIFIED


def test_a_quote_the_segment_does_not_hold_is_not_verified() -> None:
    extraction = extraction_of(divide(source=FILING))

    check = verify_citation(extraction, segment_id="s3", quote="Acme Holdings")

    assert check.status == CitationStatus.QUOTE_NOT_FOUND


# Its limits


def test_a_value_with_exactly_max_segments_leaves_is_divided() -> None:
    output = divide(source=list(range(5)), settings={"max_segments": 5})

    assert output["count"] == 5


def test_a_value_with_more_leaves_than_max_segments_fails_with_status_2() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        divide(source=list(range(6)), settings={"max_segments": 5})

    assert str(raised.value).endswith(
        "exited with status 2: segment_json found more than its max_segments of 5 leaves."
    )


# Inputs it cannot use


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({}, "segment_json needs 'source': a JSON value, or a string holding JSON."),
        (
            {"value": 1},
            "segment_json needs 'source': a JSON value, or a string holding JSON.",
        ),
        ({"source": "NaN"}, "segment_json needs a string 'source' to hold JSON; NaN is not JSON."),
        (
            {"source": "[1, Infinity]"},
            "segment_json needs a string 'source' to hold JSON; Infinity is not JSON.",
        ),
        ({"source": 1, "settings": []}, "segment_json needs 'settings' to be an object."),
        (
            {"source": 1, "settings": {"max_segments": 0}},
            "segment_json needs 'max_segments' to be a whole number from 1 to 20000.",
        ),
        (
            {"source": 1, "settings": {"max_segments": True}},
            "segment_json needs 'max_segments' to be a whole number from 1 to 20000.",
        ),
        (
            {"source": 1, "settings": {"max_segments": 20001}},
            "segment_json needs 'max_segments' to be a whole number from 1 to 20000.",
        ),
    ],
)
def test_inputs_it_cannot_use_fail_with_status_2(
    inputs: dict[str, JsonValue],
    message: str,
) -> None:
    with pytest.raises(ToolExecutionError) as raised:
        divide(**inputs)

    assert str(raised.value).endswith(f"exited with status 2: {message}")


def test_a_string_that_is_not_json_fails_with_status_2() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        divide(source="{not json")

    assert "exited with status 2: segment_json needs a string 'source' to hold JSON: " in str(
        raised.value
    )


# Kept by Azathoth


DEFINITION = TOOLS / "segment_json" / "tool.json"

WORKFLOW_ID = UUID("d4000000-0000-4000-8000-000000000101")

RUN_ID = UUID("d4000000-0000-4000-8000-000000000102")

STEP_ID = UUID("d4000000-0000-4000-8000-000000000103")


def kept_by_azathoth(
    source: JsonValue,
    store: InMemoryContentStore,
) -> StrategyOutcome:
    """Run segment_json as a workflow step does, with a content store; return what it did."""

    loaded = document(DEFINITION)
    (implementation,) = loaded.implementations
    strategy = ToolStrategy(
        metadata=StrategyMetadata(
            id=loaded.definition.id,
            name=loaded.definition.name,
            description=loaded.definition.description,
            version=loaded.definition.version,
        ),
        implementation=implementation,
        executor=ProcessToolExecutor(),
    )
    step = StepLineage(
        step=LineageStep(workflow_id=WORKFLOW_ID, run_id=RUN_ID, step_id=STEP_ID, attempt=1),
        depth=0,
        root=LineageRun(workflow_id=WORKFLOW_ID, run_id=RUN_ID),
    )
    context = Context(
        events=(
            ContextEvent(
                event_type="workflow.input.bound",
                payload={"name": "source", "value": source},
                producer="workflow-runner",
            ),
        )
    )

    async def execute() -> StrategyOutcome:
        with (
            running_step(step),
            providing_tool_content(
                ToolContentAccess(store=store, initial_context=lambda run_id: None)
            ),
        ):
            return await strategy.run(context)

    return asyncio.run(execute())


def kept_extraction(
    outcome: StrategyOutcome,
    store: InMemoryContentStore,
) -> SegmentedText:
    """Return the extraction the handle in an outcome names, from the store."""

    assert isinstance(outcome.output, dict)

    handle = extraction_handle_from_value(outcome.output["extraction"])

    assert isinstance(handle, ExtractionHandle)

    found = SegmentedText.load(store, handle.digest)

    assert found is not None

    return found


def test_its_definition_names_the_input_it_extracts_from() -> None:
    (implementation,) = document(DEFINITION).implementations

    assert implementation.extraction_source == "source"
    assert implementation.extraction_output == "extraction"


def test_azathoth_keeps_a_value_and_its_extraction() -> None:
    store = InMemoryContentStore()
    outcome = kept_by_azathoth(FILING, store)
    extraction = kept_extraction(outcome, store)
    written = json.dumps(FILING, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    assert [extraction.segment_text(each) for each in extraction.segments] == list(LEAVES)
    assert store.get(extraction.source_digest) == written.encode("utf-8")
    assert isinstance(outcome.output, dict)
    assert outcome.output["digest"] == extraction.source_digest


def test_azathoth_keeps_a_string_as_its_bytes() -> None:
    store = InMemoryContentStore()
    text = json.dumps(FILING, indent=2)

    extraction = kept_extraction(kept_by_azathoth(text, store), store)

    assert store.get(extraction.source_digest) == text.encode("utf-8")
    assert [extraction.segment_text(each) for each in extraction.segments] == list(LEAVES)


def test_azathoth_records_the_input_an_extraction_was_of() -> None:
    store = InMemoryContentStore()
    outcome = kept_by_azathoth(FILING, store)

    (record,) = (each for each in outcome.resources if each.kind == EXTRACTION_RESOURCE_KIND)

    assert record.attributes["source_input"] == "source"
    assert record.attributes["tool"] == "segment_json"
    assert record.attributes["segments"] == len(LEAVES)
