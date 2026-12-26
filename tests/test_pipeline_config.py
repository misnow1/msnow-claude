"""The rendered pre-commit config and the pins of the tools."""

import re
from pathlib import Path

import pytest
from conftest import FixtureTemplate
from pipeline_support import LANGUAGE_SETS, MAKEFILE, TYPES, length_hook, rendered_repo


@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_length_hook_covers_the_chosen_languages(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    languages = LANGUAGE_SETS[name]
    target = rendered_repo(tmp_path, released, languages)

    hook = length_hook(target)

    if not languages:
        # pre-commit installs the environment of each selected hook, even one with no files.
        assert hook["language"] == "unsupported"
        assert hook["files"] == "^$"
        assert "types_or" not in hook
        return
    assert hook["language"] == "golang"
    assert hook["language_version"] == "1.26.4"
    assert hook["additional_dependencies"] == ["github.com/boyter/scc/v4@v4.1.0"]
    assert hook["entry"] == "sh scripts/check-file-length"
    assert hook["args"] == ["--limit", "500"]
    assert hook["types_or"] == [t for language in languages for t in TYPES[language]]


def test_the_tools_are_pinned_to_exact_versions() -> None:
    makefile = MAKEFILE.read_text()

    assert re.search(r"^PRE_COMMIT_VERSION := \d+\.\d+\.\d+$", makefile, re.MULTILINE)
    timestamp = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
    assert re.search(
        rf"--python 3\.\d+ --exclude-newer {timestamp} pre-commit@\$\(PRE_COMMIT_VERSION\)",
        makefile,
    )
