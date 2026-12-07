"""Tests that document_search finds the passages of a document base that best answer a query.

Each test lays out a throwaway base of text, Markdown and PDF files, and runs
the tool as Azathoth runs it. The S3 tests stand a throwaway site in for S3,
named by AWS_ENDPOINT_URL_S3, and run only where boto3 is installed.
"""

import hashlib
import os
from pathlib import Path
from typing import Any, cast

import pytest
from azathoth.tools import ToolExecutionError
from pydantic import JsonValue

from tests.conftest import Site
from tests.harness import run

SULTAN = """\
Azathoth is the daemon sultan,
who sits at the centre of infinity.

The outer gods dance around him
to the piping of flutes.
"""

GARDEN = "Roses and tulips grow in the garden.\n\nThe gardener waters them daily.\n"


def pdf(
    *pages: str,
) -> bytes:
    """Return a PDF of one line of text on each page."""

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + b" ".join(b"%d 0 R" % (4 + 2 * index) for index in range(len(pages)))
        + b"] /Count %d >>" % len(pages),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    for index, text in enumerate(pages):
        stream = b"BT /F1 12 Tf 72 720 Td (%s) Tj ET" % text.encode("latin-1")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5 + 2 * index)
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))

    out = b"%PDF-1.4\n"
    offsets = []

    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)

    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        table,
    )

    return out


@pytest.fixture
def base(
    tmp_path: Path,
) -> Path:
    """Lay out a base of documents: two notes, a PDF, and files that are not searched."""

    folder = tmp_path / "base"
    (folder / "notes").mkdir(parents=True)
    (folder / ".hidden").mkdir()
    (folder / "notes" / "sultan.md").write_text(SULTAN, encoding="utf-8")
    (folder / "garden.txt").write_text(GARDEN, encoding="utf-8")
    (folder / "paper.pdf").write_bytes(pdf("A preface about nothing.", "Azathoth sleeps."))
    (folder / ".hidden" / "secret.md").write_text("Azathoth Azathoth Azathoth", encoding="utf-8")
    (folder / "image.png").write_bytes(b"Azathoth")
    (tmp_path / "outside.md").write_text("Azathoth outside the base.", encoding="utf-8")
    os.symlink(tmp_path / "outside.md", folder / "linked.md")

    return folder


def search(
    query: str,
    **settings: JsonValue,
) -> dict[str, Any]:
    """Run document_search with a query and settings; return what it found."""

    return cast(dict[str, Any], run("document_search", {"query": query, "settings": settings}))


def fails(
    inputs: dict[str, JsonValue],
) -> str:
    """Return why the tool failed, as Azathoth reports it."""

    with pytest.raises(ToolExecutionError) as raised:
        run("document_search", inputs)

    return str(raised.value)


# A folder


def test_the_passage_that_best_answers_comes_first_naming_its_file_and_segment(
    base: Path,
) -> None:
    found = search("daemon sultan Azathoth", folder=str(base))
    first = found["results"][0]

    assert first == {
        "rank": 1,
        "score": first["score"],
        "path": "notes/sultan.md",
        "uri": None,
        "digest": hashlib.sha256(SULTAN.encode()).hexdigest(),
        "media_type": "text/markdown",
        "segment": "s1",
        "page": None,
        "text": "Azathoth is the daemon sultan,\nwho sits at the centre of infinity.",
    }


def test_only_passages_sharing_a_word_are_found_ranked_and_counted(
    base: Path,
) -> None:
    found = search("Azathoth", folder=str(base))
    results = found["results"]

    assert isinstance(results, list)
    assert [(each["path"], each["segment"]) for each in results] == [
        ("paper.pdf", "p2.s1"),
        ("notes/sultan.md", "s1"),
    ]
    assert [each["rank"] for each in results] == [1, 2]
    assert found["searched"] == {"files": 3, "segments": 6}
    assert found["skipped"] == []


def test_a_pdf_passage_names_its_page(
    base: Path,
) -> None:
    (result,) = search("sleeps", folder=str(base))["results"]

    assert (result["segment"], result["page"], result["text"]) == (
        "p2.s1",
        2,
        "Azathoth sleeps.",
    )
    assert result["media_type"] == "application/pdf"


def test_words_are_compared_without_case_and_a_query_with_no_match_finds_nothing(
    base: Path,
) -> None:
    assert len(search("GARDENER", folder=str(base))["results"]) == 1
    assert search("Nyarlathotep", folder=str(base))["results"] == []


def test_no_more_results_than_asked_for_are_returned(
    base: Path,
) -> None:
    assert len(search("the", folder=str(base), count=2)["results"]) == 2


def test_a_file_that_cannot_be_read_is_skipped_with_why(
    base: Path,
) -> None:
    (base / "latin.txt").write_bytes("Azathoth café".encode("latin-1"))
    (base / "broken.pdf").write_bytes(b"%PDF-1.4 not really")

    found = search("Azathoth", folder=str(base))

    assert found["skipped"] == [
        {"path": "broken.pdf", "uri": None, "reason": found["skipped"][0]["reason"]},
        {
            "path": "latin.txt",
            "uri": None,
            "reason": "it is not UTF-8: unexpected end of data at byte 12.",
        },
    ]
    assert str(found["skipped"][0]["reason"]).startswith("it could not be laid out as a PDF:")
    assert found["searched"] == {"files": 3, "segments": 6}


def test_more_files_than_allowed_fail_the_search(
    base: Path,
) -> None:
    assert fails({"query": "Azathoth", "settings": {"folder": str(base), "max_files": 2}}).endswith(
        "exited with status 1: document_search found 3 files to search, more than its "
        "max_files of 2; search a narrower folder or prefix, or raise max_files."
    )


def test_more_bytes_than_allowed_fail_the_search(
    base: Path,
) -> None:
    assert "more than its max_bytes of 10;" in fails(
        {"query": "Azathoth", "settings": {"folder": str(base), "max_bytes": 10}}
    )


# Its inputs


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({}, "document_search needs a 'folder', an 's3_prefix', or both, to search."),
        (
            {"folder": "/no/such/folder"},
            "document_search needs 'folder' to be a folder; '/no/such/folder' is not one.",
        ),
        ({"s3_prefix": "/bucket/docs"}, "document_search needs 's3_prefix' to be an s3:// URI."),
        ({"s3_prefix": "s3:///docs"}, "document_search needs 's3_prefix' to name a bucket."),
        (
            {"folder": ".", "count": 51},
            "document_search needs 'count' to be a whole number from 1 to 50.",
        ),
    ],
)
def test_settings_it_cannot_use_are_refused(
    settings: dict[str, JsonValue],
    message: str,
) -> None:
    assert fails({"query": "Azathoth", "settings": settings}).endswith(
        f"exited with status 2: {message}"
    )


def test_a_query_without_a_word_is_refused() -> None:
    assert fails({"query": "?!", "settings": {"folder": "."}}).endswith(
        "exited with status 2: document_search needs 'query' to have a word in it."
    )


# S3


LISTING = b"""<?xml version="1.0" encoding="UTF-8"?>
<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
<Name>lore</Name><Prefix>docs/</Prefix><KeyCount>3</KeyCount><MaxKeys>1000</MaxKeys>
<IsTruncated>false</IsTruncated>
<Contents><Key>docs/sultan.md</Key><Size>%d</Size><ETag>"a"</ETag>
<LastModified>2026-12-01T00:00:00.000Z</LastModified><StorageClass>STANDARD</StorageClass></Contents>
<Contents><Key>docs/garden.txt</Key><Size>%d</Size><ETag>"b"</ETag>
<LastModified>2026-12-01T00:00:00.000Z</LastModified><StorageClass>STANDARD</StorageClass></Contents>
<Contents><Key>docs/image.png</Key><Size>8</Size><ETag>"c"</ETag>
<LastModified>2026-12-01T00:00:00.000Z</LastModified><StorageClass>STANDARD</StorageClass></Contents>
</ListBucketResult>
""" % (len(SULTAN.encode()), len(GARDEN.encode()))


@pytest.fixture
def s3(
    site: Site,
    monkeypatch: pytest.MonkeyPatch,
) -> Site:
    """Stand the throwaway site in for S3, holding two notes under s3://lore/docs/."""

    pytest.importorskip("boto3")
    site.serve("/lore", LISTING, "application/xml")
    site.serve("/lore/docs/sultan.md", SULTAN.encode(), "text/markdown", ETag='"a"')
    site.serve("/lore/docs/garden.txt", GARDEN.encode(), "text/plain", ETag='"b"')

    for name, value in {
        "AWS_ENDPOINT_URL_S3": site.base,
        "AWS_ACCESS_KEY_ID": "made-up",
        "AWS_SECRET_ACCESS_KEY": "made-up",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_EC2_METADATA_DISABLED": "true",
    }.items():
        monkeypatch.setenv(name, value)

    return site


def test_documents_under_an_s3_prefix_are_searched_and_named_by_uri(
    s3: Site,
) -> None:
    found = search("daemon sultan", s3_prefix="s3://lore/docs/")
    first = found["results"][0]

    assert (first["path"], first["uri"], first["segment"]) == (
        None,
        "s3://lore/docs/sultan.md",
        "s1",
    )
    assert found["searched"] == {"files": 2, "segments": 4}
    assert not any(path.endswith("image.png") for path in s3.asked)


def test_a_folder_and_a_prefix_are_searched_together(
    s3: Site,
    base: Path,
) -> None:
    found = search("gardener", folder=str(base), s3_prefix="s3://lore/docs/")

    assert [(each["path"], each["uri"]) for each in found["results"]] == [
        ("garden.txt", None),
        (None, "s3://lore/docs/garden.txt"),
    ]
