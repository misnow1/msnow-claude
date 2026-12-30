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
from pipeline_support import (
    LANGUAGE_SETS,
    MAKEFILE,
    PYTHON_FILES,
    TYPES,
    length_hook,
    rendered_repo,
)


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
    image = r"ghcr\.io/astral-sh/uv:\d+\.\d+\.\d+-python3\.\d+-[a-z]+-slim@sha256:[0-9a-f]{64}"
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
    assert re.search(r"^RUN (--mount=\S+ )?uv sync --locked$", dockerfile, re.MULTILINE)


def test_the_docker_context_leaves_out_the_environment_and_caches(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])

    lines = (target / ".dockerignore").read_text().splitlines()

    assert {".git", ".venv"} <= set(lines)


MARKDOWNLINT_REPO = "https://github.com/DavidAnson/markdownlint-cli2"
# Third-party files are not ours to fix. The length hook leaves the same folders alone.
VENDORED = r"(^|/)(_?vendor|third_party|node_modules)/"


def hooks_by_id(target: Path) -> dict[str, dict[str, Any]]:
    config = yaml.safe_load((target / ".pre-commit-config.yaml").read_text())
    return {hook["id"]: hook for repo in config["repos"] for hook in repo["hooks"]}


@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_markdownlint_enables_only_rule_md034(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])

    config = yaml.safe_load((target / ".markdownlint-cli2.yaml").read_text())

    assert config == {"config": {"default": False, "MD034": True}}


@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_the_markdownlint_hook_is_pinned_and_checks_markdown_files_at_the_commit_stage(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])
    raw = (target / ".pre-commit-config.yaml").read_text()
    repos = [r for r in yaml.safe_load(raw)["repos"] if r["repo"] == MARKDOWNLINT_REPO]

    (repo,) = repos
    (hook,) = repo["hooks"]

    # The rev is a full commit, with the tag in a comment, because a tag can move (ADR 0008).
    assert re.fullmatch(r"[0-9a-f]{40}", repo["rev"])
    assert re.search(rf"rev: {repo['rev']} +# frozen: v\d+\.\d+\.\d+", raw)
    assert hook["id"] == "markdownlint-cli2"
    assert hook["alias"] == "markdownlint"  # so that `make markdownlint` runs this hook
    assert hook["stages"] == ["pre-commit"]
    assert hook["files"] == r"\.md$"
    assert hook["exclude"] == VENDORED
    # A pinned Node. markdownlint-cli2 needs 22 or later.
    assert re.fullmatch(r"(2[2-9]|[3-9]\d)\.\d+\.\d+", hook["language_version"])


@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_the_links_hook_runs_the_pinned_lychee_script_offline_on_markdown_files(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])

    hook = hooks_by_id(target)["links"]

    assert hook["language"] == "unsupported"
    assert hook["entry"] == "sh scripts/lychee"
    # --offline: no external link can fail the check. --root-dir: GitHub resolves /docs/a.md
    # from the root of the repo, so lychee must too.
    assert hook["args"] == ["--offline", "--no-progress", "--root-dir", "."]
    assert hook["files"] == r"\.md$"
    assert hook["exclude"] == VENDORED
    assert hook["require_serial"] is True
    assert hook["stages"] == ["pre-commit"]
    assert hook.get("pass_filenames", True) is True


@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_the_prose_hook_runs_the_exempt_list_check_on_markdown_files(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])

    hook = hooks_by_id(target)["prose"]

    assert hook["language"] == "unsupported"
    assert hook["entry"] == "sh scripts/check-prose"
    assert hook["files"] == r"\.md$"
    assert hook["exclude"] == VENDORED
    # One run downloads the linter once, and the lines about the list print once.
    assert hook["require_serial"] is True
    assert hook["stages"] == ["pre-commit"]
    assert hook.get("pass_filenames", True) is True
    assert "args" not in hook


@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_a_new_repo_has_an_empty_prose_exempt_list_that_says_it_can_only_shrink(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])

    lines = (target / ".prose-lint-exempt").read_text().splitlines()

    assert [line for line in lines if line.strip() and not line.startswith("#")] == []
    assert any("can only shrink" in line for line in lines)
    assert any("in every repo" in line for line in lines)  # the prose job is in shared.yml


CONVENTIONAL_REPO = "https://github.com/compilerla/conventional-pre-commit"


@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_the_commit_message_hook_is_pinned_and_runs_only_at_the_commit_msg_stage(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])
    raw = (target / ".pre-commit-config.yaml").read_text()
    repos = [r for r in yaml.safe_load(raw)["repos"] if r["repo"] == CONVENTIONAL_REPO]

    (repo,) = repos
    (hook,) = repo["hooks"]

    assert re.fullmatch(r"[0-9a-f]{40}", repo["rev"])
    assert re.search(rf"rev: {repo['rev']} +# frozen: v\d+\.\d+\.\d+", raw)
    assert hook["id"] == "conventional-pre-commit"
    assert hook["stages"] == ["commit-msg"]
    # With no --strict, a fixup! commit and a merge commit pass.
    assert "args" not in hook
