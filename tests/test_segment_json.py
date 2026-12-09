"""Tests that segment_json divides a JSON value into segments a citation can name.

Each test runs the tool as Azathoth runs it, and reads what it returns as
Azathoth's own segmented text, so a citation Azathoth checks against one of
its segments is checked against exactly what these tests see.
"""

import hashlib
import json

import pytest
from azathoth.citations import CitationStatus, SegmentedText, verify_citation
from azathoth.tools import ToolExecutionError
from pydantic import JsonValue

from tests.harness import run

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
    output = divide(value=FILING)
    extraction = extraction_of(output)

    assert texts(output) == list(LEAVES)
    assert [each.id for each in extraction.segments] == [f"s{n}" for n in range(1, 12)]
    assert extraction.text == "\n\n".join(LEAVES)
    assert output["count"] == len(LEAVES)


def test_the_extraction_names_the_tool_its_version_and_what_it_divided() -> None:
    output = divide(value=FILING)
    extraction = extraction_of(output)

    assert (extraction.tool, extraction.version) == ("segment_json", "1.0.0")
    assert extraction.media_type == "application/json"
    assert output["digest"] == extraction.source_digest == canonical_digest(FILING)


def test_the_same_value_is_divided_the_same_way_whatever_order_its_keys_came_in() -> None:
    reordered = dict(reversed(list(FILING.items())))

    assert divide(value=reordered) == divide(value=FILING)


def test_a_string_is_written_as_it_is_and_every_other_leaf_as_json() -> None:
    output = divide(
        value={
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
    output = divide(value={"a.b": 1, "": 2, "名前": 3, "_ok9": 4, "9lives": 5})

    assert texts(output) == ['[""]: 2', '["9lives"]: 5', "_ok9: 4", '["a.b"]: 1', '["名前"]: 3']


def test_a_leaf_at_the_root_is_its_value_alone() -> None:
    assert texts(divide(value="hello")) == ["hello"]
    assert texts(divide(value=42)) == ["42"]
    assert texts(divide(value=None)) == ["null"]
    assert texts(divide(value={})) == ["{}"]
    assert texts(divide(value=[])) == ["[]"]
    assert texts(divide(value=[["a"]])) == ["[0][0]: a"]


def test_an_empty_string_at_the_root_is_written_so_no_segment_is_empty() -> None:
    assert texts(divide(value="")) == ['""']


def test_the_text_is_in_nfc_and_every_segment_lies_where_it_says() -> None:
    output = divide(value={"cafe": "Café", "list": ["é", "plain"]})
    extraction = extraction_of(output)

    assert texts(output) == ["cafe: Café", "list[0]: é", "list[1]: plain"]

    for previous, current in zip(extraction.segments, extraction.segments[1:], strict=False):
        assert extraction.text[previous.end : current.start] == "\n\n"


def test_a_deeply_nested_value_is_divided_without_recursing() -> None:
    value: JsonValue = "bottom"

    for _ in range(400):
        value = [value]

    assert texts(divide(value=value)) == ["[0]" * 400 + ": bottom"]


# A value given as JSON text


def test_json_text_is_divided_as_its_value_and_digested_as_given() -> None:
    text = json.dumps(FILING, indent=2)
    output = divide(json_text=text)

    assert texts(output) == list(LEAVES)
    assert output["digest"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert extraction_of(output).source_digest == output["digest"]


def test_json_text_nested_too_deeply_to_read_fails_with_status_2() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        divide(json_text="[" * 200000 + "]" * 200000)

    assert str(raised.value).endswith(
        "exited with status 2: segment_json found 'json_text' nested too deeply to read."
    )


# Citing a segment


def test_a_quote_copied_from_a_segment_verifies_against_it() -> None:
    extraction = extraction_of(divide(value=FILING))

    check = verify_citation(extraction, segment_id="s3", quote="Acme Corporation")

    assert check.status == CitationStatus.VERIFIED


def test_a_quote_the_segment_does_not_hold_is_not_verified() -> None:
    extraction = extraction_of(divide(value=FILING))

    check = verify_citation(extraction, segment_id="s3", quote="Acme Holdings")

    assert check.status == CitationStatus.QUOTE_NOT_FOUND


# Its limits


def test_a_value_with_exactly_max_segments_leaves_is_divided() -> None:
    output = divide(value=list(range(5)), settings={"max_segments": 5})

    assert output["count"] == 5


def test_a_value_with_more_leaves_than_max_segments_fails_with_status_2() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        divide(value=list(range(6)), settings={"max_segments": 5})

    assert str(raised.value).endswith(
        "exited with status 2: segment_json found more than its max_segments of 5 leaves."
    )


# Inputs it cannot use


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({}, "segment_json needs exactly one of 'value' and 'json_text'."),
        (
            {"value": 1, "json_text": "1"},
            "segment_json needs exactly one of 'value' and 'json_text'.",
        ),
        ({"json_text": 1}, "segment_json needs 'json_text' to be a string."),
        ({"json_text": "NaN"}, "segment_json needs 'json_text' to hold JSON; NaN is not JSON."),
        (
            {"json_text": "[1, Infinity]"},
            "segment_json needs 'json_text' to hold JSON; Infinity is not JSON.",
        ),
        ({"value": 1, "settings": []}, "segment_json needs 'settings' to be an object."),
        (
            {"value": 1, "settings": {"max_segments": 0}},
            "segment_json needs 'max_segments' to be a whole number from 1 to 20000.",
        ),
        (
            {"value": 1, "settings": {"max_segments": True}},
            "segment_json needs 'max_segments' to be a whole number from 1 to 20000.",
        ),
        (
            {"value": 1, "settings": {"max_segments": 20001}},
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


def test_json_text_that_is_not_json_fails_with_status_2() -> None:
    with pytest.raises(ToolExecutionError) as raised:
        divide(json_text="{not json")

    assert "exited with status 2: segment_json needs 'json_text' to hold JSON: " in str(
        raised.value
    )
