"""Tests for the check that every tool says how far it is trusted and what it touches.

Each test lays out a throwaway repository with the tools given, and runs
the checker over it, as `make check` and CI run it over this one. A tool
another server runs is laid out as `azathoth tool from-mcp` writes one.
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]

CHECKER = ROOT / ".github" / "scripts" / "check_tools.py"

DEFINITION = b'{"definition": {"name": "sql_query"}}\n'

DIGEST = f"sha256:{hashlib.sha256(DEFINITION).hexdigest()}"


def tool(
    root: Path,
    name: str,
    trust: object,
    *,
    files: tuple[str, ...] = ("tool.json", "README.md", "trust.json"),
) -> None:
    """Lay out one tool's folder, with the files named, and its trust as given."""

    folder = root / "tools" / name
    folder.mkdir(parents=True)

    if "tool.json" in files:
        (folder / "tool.json").write_bytes(DEFINITION)
    if "README.md" in files:
        (folder / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    if "trust.json" in files:
        (folder / "trust.json").write_text(json.dumps(trust), encoding="utf-8")


def trusted(
    **changes: object,
) -> dict[str, object]:
    """Return a reviewed tool's trust, changed as given."""

    return {
        "tier": "reviewed",
        "digest": DIGEST,
        "side_effects": ["read"],
        "data_labels": ["public", "internal"],
        "reviewed_by": "eris",
        **changes,
    }


def check(
    root: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the checker over a repository."""

    return subprocess.run(
        (sys.executable, str(CHECKER), str(root)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def problems(
    root: Path,
) -> list[str]:
    """Return what the checker found wrong, one line each, after asserting it failed."""

    checked = check(root)

    assert checked.returncode == 1, checked.stdout

    return checked.stderr.splitlines()[:-1]


def test_this_repositorys_tools_are_all_declared() -> None:
    checked = check(ROOT)

    assert checked.returncode == 0, checked.stderr


def test_a_repository_without_tools_passes(
    tmp_path: Path,
) -> None:
    checked = check(tmp_path)

    assert checked.returncode == 0
    assert checked.stdout == "No tool yet.\n"


def test_a_tool_of_every_tier_declared_in_full_passes(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", trusted(tier="official"))
    tool(tmp_path, "sql_execute", trusted(side_effects=["read", "write", "delete"]))
    tool(tmp_path, "word_count", trusted(tier="community", side_effects=[], reviewed_by=None))

    checked = check(tmp_path)

    assert checked.returncode == 0, checked.stderr
    assert checked.stdout == "3 tools say how far they are trusted and what they touch.\n"


def test_a_tool_without_its_files_fails(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", trusted(), files=("tool.json",))

    assert problems(tmp_path) == [
        "tools/sql_query: has no README.md.",
        "tools/sql_query: has no trust.json.",
    ]


def test_a_tier_outside_the_three_fails(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", trusted(tier="trusted"))

    assert problems(tmp_path) == [
        "tools/sql_query: tier is 'trusted', not official, reviewed or community.",
    ]


def test_a_digest_that_is_not_the_definitions_fails(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", trusted(digest="sha256:" + "0" * 64))

    assert problems(tmp_path) == [
        f"tools/sql_query: digest does not match tool.json, whose digest is {DIGEST}.",
    ]


def test_an_undeclared_side_effect_or_label_fails(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", trusted(side_effects=["read", "launch"], data_labels=["secret"]))

    assert problems(tmp_path) == [
        "tools/sql_query: side_effects names 'launch', not one of read, write, delete, send "
        "or spend.",
        "tools/sql_query: data_labels names 'secret', not one of public, internal or restricted.",
    ]


def test_a_tool_must_name_the_labels_it_handles(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", trusted(data_labels=[]))

    assert problems(tmp_path) == [
        "tools/sql_query: data_labels names none; a tool handles public data at least.",
    ]


def test_a_reviewed_tool_names_its_reviewer_and_a_community_one_none(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", trusted(reviewed_by=None))
    tool(tmp_path, "word_count", trusted(tier="community"))

    assert problems(tmp_path) == [
        "tools/sql_query: a reviewed tool names who reviewed it, as reviewed_by.",
        "tools/word_count: a community tool has not been reviewed; its reviewed_by is null.",
    ]


def test_missing_and_unknown_fields_fail(
    tmp_path: Path,
) -> None:
    declared = trusted(safe=True)
    del declared["side_effects"]
    tool(tmp_path, "sql_query", declared)

    assert problems(tmp_path) == [
        "tools/sql_query: trust.json has no side_effects.",
        "tools/sql_query: trust.json has safe, which TRUST.md does not define.",
    ]


def test_trust_that_is_not_json_fails(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", None)
    (tmp_path / "tools" / "sql_query" / "trust.json").write_text("{", encoding="utf-8")

    assert problems(tmp_path)[0].startswith("tools/sql_query: trust.json is not JSON:")


@pytest.mark.parametrize("count", [1, 2])
def test_the_failure_says_how_many_tools_failed(
    tmp_path: Path,
    count: int,
) -> None:
    for index in range(count):
        tool(tmp_path, f"tool_{index}", trusted(tier="trusted"))

    checked = check(tmp_path)

    assert checked.stderr.splitlines()[-1] == (
        f"{count} of {count} tool{'' if count == 1 else 's'} fail TRUST.md's rules."
    )


def test_trust_md_names_every_tier_side_effect_and_label() -> None:
    policy = " ".join((ROOT / "TRUST.md").read_text(encoding="utf-8").split())

    for name in (
        "## official",
        "## reviewed",
        "## community",
        "`read`",
        "`write`",
        "`delete`",
        "`send`",
        "`spend`",
        "`public`",
        "`internal`",
        "`restricted`",
        "`digest`",
        "`reviewed_by`",
        "## A Tool Runs in a Process of Its Own",
        "## A Tool Another Server Runs",
        "`schema_digest`",
        "`credentials.authorization`",
        "`timeout_seconds`",
        "## Changing Tier",
        "## A Tool That Says Less Than It Does",
    ):
        assert name in policy, name


# A tool's source


TOOL_ID = "c9000000-0000-4000-8000-000000000001"

SOURCE = "import json\nimport sys\n\njson.dump(json.load(sys.stdin), sys.stdout)\n"


def implementation(
    number: int = 1,
    runtime: str = "process",
    source: str | None = SOURCE,
) -> dict[str, object]:
    """Return one implementation of the tool, carrying the source given."""

    found: dict[str, object] = {
        "id": f"c9000000-0000-4000-8000-00000000001{number}",
        "tool_id": TOOL_ID,
        "tool_version": "1.0.0",
        "version": "1.0.0",
        "runtime": runtime,
    }

    if source is not None:
        found["source"] = source

    return found


def sourced(
    root: Path,
    implementations: list[dict[str, object]],
    *,
    beside: str | None = SOURCE,
    name: str = "sql_query",
    **changes: object,
) -> None:
    """Lay out a reviewed tool of these implementations, its source beside it when given.

    Its trust is a reviewed tool's, pinned to the definition, and changed as given.
    """

    folder = root / "tools" / name
    folder.mkdir(parents=True)
    definition = (
        json.dumps(
            {"definition": {"id": TOOL_ID, "name": name}, "implementations": implementations},
            indent=2,
        )
        + "\n"
    ).encode()

    (folder / "tool.json").write_bytes(definition)
    (folder / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    (folder / "trust.json").write_text(
        json.dumps(trusted(digest=f"sha256:{hashlib.sha256(definition).hexdigest()}", **changes)),
        encoding="utf-8",
    )

    if beside is not None:
        (folder / f"{name}.py").write_text(beside, encoding="utf-8")


def test_a_tool_carrying_the_source_beside_it_passes(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation()])

    checked = check(tmp_path)

    assert checked.returncode == 0, checked.stderr
    assert checked.stdout == "1 tool says how far it is trusted and what it touches.\n"


def test_a_tool_that_runs_no_source_needs_none_beside_it(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation(runtime="workflow", source=None)], beside=None)

    checked = check(tmp_path)

    assert checked.returncode == 0, checked.stderr


def test_a_definition_that_does_not_carry_the_source_beside_it_fails(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation(1), implementation(2, source="print('{}')\n")])

    assert problems(tmp_path) == [
        "tools/sql_query: implementation c9000000-0000-4000-8000-000000000012 does not carry "
        "sql_query.py; run make tools, then review its digest.",
    ]


def test_a_process_implementation_without_a_source_does_not_carry_it(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation(source=None)])

    assert problems(tmp_path) == [
        "tools/sql_query: implementation c9000000-0000-4000-8000-000000000011 does not carry "
        "sql_query.py; run make tools, then review its digest.",
    ]


def test_a_source_that_is_not_beside_its_definition_fails(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation()], beside=None)

    assert problems(tmp_path) == [
        "tools/sql_query: implementation c9000000-0000-4000-8000-000000000011 runs a source, "
        "but sql_query.py is not beside it.",
    ]


def test_a_tool_that_would_run_in_azathoths_own_process_fails(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [implementation(runtime="python")])

    assert problems(tmp_path) == [
        "tools/sql_query: implementation c9000000-0000-4000-8000-000000000011 runs in "
        "Azathoth's own process; a tool here runs in a process of its own.",
    ]


def test_a_definition_that_is_not_json_fails(
    tmp_path: Path,
) -> None:
    tool(tmp_path, "sql_query", None)
    folder = tmp_path / "tools" / "sql_query"
    (folder / "tool.json").write_text("{", encoding="utf-8")
    (folder / "trust.json").write_text(
        json.dumps(trusted(digest=f"sha256:{hashlib.sha256(b'{').hexdigest()}")),
        encoding="utf-8",
    )

    (found,) = problems(tmp_path)

    assert found.startswith("tools/sql_query: tool.json is not JSON:")


# A tool another server runs


SCHEMAS = "ab44b8dc15fe419b36f3fb80cbaac3cc3f103a0229a663dc609ab81fe3cf40a3"

REMOTE = "c9000000-0000-4000-8000-000000000011"


def remote(
    *,
    server: dict[str, object] | None = None,
    tool: object = "search",
    schema_digest: object = SCHEMAS,
    authorization: str | None = "SEARCH_TOKEN",
    **changes: object,
) -> dict[str, object]:
    """Return an MCP implementation as `tool from-mcp` writes one, changed as given."""

    binding: dict[str, object] = {
        "server": {"url": "https://mcp.example.com/mcp"} if server is None else server,
        "tool": tool,
        "schema_digest": schema_digest,
    }

    if authorization is not None:
        binding["credentials"] = {"authorization": authorization}

    return {
        **implementation(source=None, runtime="mcp"),
        "timeout_seconds": 30.0,
        "mcp": binding,
        **changes,
    }


def test_a_tool_another_server_runs_over_https_passes(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote()], beside=None, side_effects=["read", "spend"])

    checked = check(tmp_path)

    assert checked.returncode == 0, checked.stderr


def test_a_server_that_needs_no_key_passes(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote(authorization=None)], beside=None)

    checked = check(tmp_path)

    assert checked.returncode == 0, checked.stderr


def test_a_server_the_tool_would_start_with_a_command_fails(
    tmp_path: Path,
) -> None:
    sourced(
        tmp_path,
        [remote(server={"command": ["npx", "-y", "@acme/search"]}, authorization=None)],
        beside=None,
    )

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} starts its MCP server with a command; a tool "
        "here reaches its server over https, so it runs no code this repository does not hold.",
    ]


@pytest.mark.parametrize(
    "server",
    [
        {"url": "http://mcp.example.com/mcp"},
        {"url": "https:///mcp"},
        {"url": 7},
        {},
    ],
)
def test_a_server_not_reached_over_https_fails(
    tmp_path: Path,
    server: dict[str, object],
) -> None:
    sourced(tmp_path, [remote(server=server)], beside=None)

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} reaches its MCP server at "
        f"{server.get('url')!r}, not an https URL.",
    ]


@pytest.mark.parametrize(
    "url",
    [
        "https://eris:hunter2@mcp.example.com/mcp",
        "https://eris@mcp.example.com/mcp",
        "https://mcp.example.com/mcp?api_key=hunter2",
    ],
)
def test_a_server_url_carrying_a_key_fails(
    tmp_path: Path,
    url: str,
) -> None:
    sourced(tmp_path, [remote(server={"url": url})], beside=None)

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} carries something in its server's URL beyond "
        "where it is; a key is named by credentials.authorization, and read when each call is "
        "made.",
    ]


def test_a_server_url_with_a_fragment_fails(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote(server={"url": "https://mcp.example.com/mcp#tools"})], beside=None)

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} reaches its MCP server at a URL with a "
        "fragment.",
    ]


def test_a_tool_that_names_no_tool_or_pins_no_schemas_fails(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote(tool="", schema_digest="ABC")], beside=None)

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} names no tool its MCP server serves.",
        f"tools/sql_query: implementation {REMOTE} pins no schemas; its schema_digest is 64 "
        "lowercase hex characters.",
    ]


def test_an_mcp_implementation_without_a_binding_fails(
    tmp_path: Path,
) -> None:
    unbound = remote()
    del unbound["mcp"]
    sourced(tmp_path, [unbound], beside=None)

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} names no MCP binding.",
    ]


@pytest.mark.parametrize("timeout", [None, 0, -5.0, True, "30"])
def test_a_tool_another_server_runs_without_a_timeout_fails(
    tmp_path: Path,
    timeout: object,
) -> None:
    unbounded = remote(timeout_seconds=timeout)

    if timeout is None:
        del unbounded["timeout_seconds"]

    sourced(tmp_path, [unbounded], beside=None)

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} sets no timeout_seconds; a call of another "
        "server is bounded.",
    ]


def test_a_tool_another_server_runs_grants_no_variables(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote(environment=["AWS_SECRET_ACCESS_KEY"])], beside=None)

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} grants environment variables; a server "
        "reached over https is sent none.",
    ]


def test_a_source_beside_a_tool_another_server_runs_fails(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote()])

    assert problems(tmp_path) == [
        "tools/sql_query: sql_query.py is beside a tool another server runs, which runs no source.",
    ]


def test_a_tool_another_server_runs_declares_that_it_reads(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote()], beside=None, side_effects=["spend"])

    assert problems(tmp_path) == [
        "tools/sql_query: a tool another server runs declares read: it reads what that server "
        "says.",
    ]


def test_a_tool_another_server_runs_never_handles_restricted_data(
    tmp_path: Path,
) -> None:
    sourced(tmp_path, [remote()], beside=None, data_labels=["public", "restricted"])

    assert problems(tmp_path) == [
        "tools/sql_query: a tool another server runs sends what it is given to that server, so "
        "it never handles restricted data.",
    ]


def test_every_rule_a_tool_another_server_runs_breaks_is_named(
    tmp_path: Path,
) -> None:
    sourced(
        tmp_path,
        [remote(server={"url": "http://mcp.example.com/mcp"}, tool=None, timeout_seconds=0)],
        side_effects=[],
        data_labels=["restricted"],
    )

    assert problems(tmp_path) == [
        f"tools/sql_query: implementation {REMOTE} reaches its MCP server at "
        "'http://mcp.example.com/mcp', not an https URL.",
        f"tools/sql_query: implementation {REMOTE} names no tool its MCP server serves.",
        f"tools/sql_query: implementation {REMOTE} sets no timeout_seconds; a call of another "
        "server is bounded.",
        "tools/sql_query: sql_query.py is beside a tool another server runs, which runs no source.",
        "tools/sql_query: a tool another server runs declares read: it reads what that server "
        "says.",
        "tools/sql_query: a tool another server runs sends what it is given to that server, so "
        "it never handles restricted data.",
    ]
