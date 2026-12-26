"""The rendered pre-commit config and the pins of the tools."""

import configparser
import json
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import FixtureTemplate
from pipeline_support import LANGUAGE_SETS, MAKEFILE, TYPES, length_hook, rendered_repo

PYTHON_FILES = {
    ".dockerignore",
    ".github/workflows/python.yml",
    "Dockerfile.test",
    "make/python.mk",
    "mypy.ini",
    "ruff.toml",
}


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


def python_hooks(target: Path) -> dict[str, dict[str, Any]]:
    config = yaml.safe_load((target / ".pre-commit-config.yaml").read_text())
    hooks = [hook for repo in config["repos"] for hook in repo["hooks"]]
    return {hook["id"]: hook for hook in hooks if hook["id"].startswith("python-")}


def test_a_repo_with_no_language_gets_no_python_file(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, [])

    assert [name for name in PYTHON_FILES if (target / name).exists()] == []
    assert python_hooks(target) == {}


def test_a_python_repo_gets_every_python_file(tmp_path: Path, released: FixtureTemplate) -> None:
    target = rendered_repo(tmp_path, released, ["python"])

    assert [name for name in sorted(PYTHON_FILES) if not (target / name).is_file()] == []


def test_the_python_hooks_call_the_make_targets_on_python_files_only(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])

    hooks = python_hooks(target)

    assert sorted(hooks) == ["python-format", "python-lint"]
    for name, hook in hooks.items():
        assert hook["entry"] == f"make {name}"
        assert hook["language"] == "unsupported"
        assert hook["pass_filenames"] is False
        assert hook["stages"] == ["pre-commit"]
        assert hook["types_or"] == ["python", "pyi"]


def test_ruff_enforces_the_complexity_limit_of_10(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])

    config = tomllib.loads((target / "ruff.toml").read_text())

    assert "C90" in config["lint"]["select"]
    assert config["lint"]["mccabe"]["max-complexity"] == 10
    assert config["line-length"] == 100
    # Ruff reads the target version from `requires-python` of the project.
    assert "target-version" not in config
    assert {"vendor", "_vendor", "third_party", "node_modules"} <= set(config["extend-exclude"])


def test_mypy_is_strict_and_reads_the_whole_project(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])
    mypy = configparser.ConfigParser()
    mypy.read(target / "mypy.ini")

    settings = mypy["mypy"]

    assert settings.getboolean("strict") is True
    assert settings["files"] == "."
    # Two `conftest.py` files in a project are not one duplicate module.
    assert settings.getboolean("explicit_package_bases") is True
    assert settings["mypy_path"] == "src"
    # A build copy of the source, which git ignores, is not a second module.
    assert settings.getboolean("exclude_gitignore") is True
    assert "python_version" not in settings
    assert re.search(settings["exclude"], "sub/vendor/x.py")
    assert not re.search(settings["exclude"], "src/pkg/x.py")


def test_the_python_tools_and_the_image_are_pinned(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])

    makefile = (target / "make" / "python.mk").read_text()
    dockerfile = (target / "Dockerfile.test").read_text()

    assert re.search(r"^PIP_AUDIT_VERSION := \d+\.\d+\.\d+$", makefile, re.MULTILINE)
    timestamp = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
    assert re.search(
        rf"--python 3\.\d+ --exclude-newer {timestamp} pip-audit@\$\(PIP_AUDIT_VERSION\)", makefile
    )
    # A tag and a digest. The tag lets Dependabot follow the image, and the digest pins it.
    image = r"ghcr\.io/astral-sh/uv:\d+\.\d+\.\d+-python3\.\d+-bookworm-slim@sha256:[0-9a-f]{64}"
    assert re.search(rf"^FROM {image}$", dockerfile, re.MULTILINE)


def test_the_docker_test_reports_coverage_and_sets_no_minimum(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])
    dockerfile = (target / "Dockerfile.test").read_text()

    (cmd,) = [line for line in dockerfile.splitlines() if line.startswith("CMD ")]
    command = json.loads(cmd.removeprefix("CMD "))

    assert command[:4] == ["uv", "run", "--locked", "pytest"]
    assert "--cov" in command
    assert not [arg for arg in command if "fail-under" in arg or "fail_under" in arg]
    assert "RUN uv sync --locked" in dockerfile


def test_the_docker_context_leaves_out_the_environment_and_caches(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])

    lines = (target / ".dockerignore").read_text().splitlines()

    assert {".git", ".venv"} <= set(lines)
