"""Tests that the repository says what it holds, how a tool is laid out, and its license."""

from pathlib import Path

ROOT = Path(__file__).parents[1]


def text(
    name: str,
) -> str:
    """Return one of the repository's documents, its lines joined."""

    return " ".join((ROOT / name).read_text(encoding="utf-8").split())


def test_the_readme_says_what_a_tool_is_and_how_to_install_one() -> None:
    readme = text("README.md")

    for words in (
        "# Azathoth Tools",
        "`tools/<name>/tool.json`",
        "`tools/<name>/README.md`",
        "`tools/<name>/<name>.py`",
        "`make tools`",
        "a process of its own",
        "azathoth tool import tools/<name>/tool.json",
        "official",
        "reviewed",
        "community",
        "](TRUST.md)",
        "](CONTRIBUTING.md)",
        "](https://github.com/EldritchInc/azathoth)",
    ):
        assert words in readme, words


def test_it_is_mit_licensed_by_eldritch() -> None:
    license_text = text("LICENSE")

    assert license_text.startswith("MIT License Copyright (c) 2026 Eldritch, Inc.")
    assert "MIT" in text("README.md")


def test_every_gate_runs_with_the_settings_azathoth_uses() -> None:
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    for setting in (
        "line-length = 100",
        'target-version = "py311"',
        "strict = true",
        'testpaths = ["tests"]',
    ):
        assert setting in project, setting

    requirements = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8").split()

    assert requirements == ["azathoth-ai[documents,mcp,worker]>=1.7.3", "mypy", "pytest", "ruff"]


def test_contributing_says_how_a_tools_source_reaches_its_definition() -> None:
    contributing = text("CONTRIBUTING.md")

    for words in ("`<name>.py`", "make tools", "python .github/scripts/embed_tools.py"):
        assert words in contributing, words
