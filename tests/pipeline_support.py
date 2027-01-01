"""Helpers for the pipeline tests: repos with the template rendered, make, and the real tools."""

import json
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from conftest import (
    GIT_ENV,
    REPO_ROOT,
    FixtureTemplate,
    commit_all,
    git,
    make_repo,
    render,
    write_files,
)

TYPES = {"python": ["python", "pyi"]}
# The files that the template writes only for the language python.
PYTHON_FILES = {
    ".dockerignore",
    ".github/workflows/python.yml",
    "Dockerfile.test",
    "make/python.mk",
    "mypy.ini",
    "ruff.toml",
}
# The files that the template writes for any language, and not for a repo with no language.
ANY_LANGUAGE_FILES = {".github/workflows/file-length.yml"}
LANGUAGE_SETS = {"none": [], "python": ["python"]}


def rendered_repo(
    tmp_path: Path, released: FixtureTemplate, languages: list[str], automerge: str = "native"
) -> Path:
    """A new repo with the template rendered for the languages."""
    target = make_repo(tmp_path / "repo")
    render(released.path, target, languages, automerge)
    return target


# The checks that the ruleset requires for both answers to `automerge`, for each set of languages.
BASE_CHECKS = {
    "none": ["markdownlint", "links", "prose", "pull-request-title"],
    "python": [
        "file-length",
        "markdownlint",
        "links",
        "prose",
        "pull-request-title",
        "python-lint",
        "python-typecheck",
        "python-test",
    ],
}


def expected_checks(name: str, automerge: str) -> list[str]:
    """The checks that the ruleset requires. With `native`, auto-merge must wait for the guard."""
    return BASE_CHECKS[name] + (["guard"] if automerge == "native" else [])


# The jobs that the ruleset leaves out on purpose, and why.
# - python-audit can fail with no change in the pull request. It would block each merge (ADR 0009).
# - auto-merge and sweep do work for Dependabot pull requests only. Their result gates nothing.
NOT_REQUIRED = {
    "native": {"python-audit", "auto-merge"},
    "sweep": {"python-audit", "sweep"},
}


def required_checks(target: Path) -> list[str]:
    """The check names in the ruleset body of the settings script, read from its dry run."""
    result = subprocess.run(
        ["sh", "scripts/github-settings", "--dry-run", "--repo", "o/r"],
        cwd=target,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    lines = result.stdout.splitlines()
    body = next(
        lines[i + 1] for i, line in enumerate(lines) if "/rulesets" in line and "(read" not in line
    )
    (rule,) = [r for r in json.loads(body)["rules"] if r["type"] == "required_status_checks"]
    return [check["context"] for check in rule["parameters"]["required_status_checks"]]


def length_hook(target: Path) -> dict[str, Any]:
    config = yaml.safe_load((target / ".pre-commit-config.yaml").read_text())
    hooks = [hook for repo in config["repos"] for hook in repo["hooks"] if hook["id"] == "length"]
    assert len(hooks) == 1
    hook: dict[str, Any] = hooks[0]
    return hook


MAKEFILE = REPO_ROOT / "template" / "Makefile"
STUB = """#!/bin/sh
# A stand-in for pre-commit. It logs the call and prints each argument on its own line.
echo called >> "$0.log"
for arg; do printf '%s\\n' "$arg"; done
"""


def stub_pre_commit(root: Path) -> Path:
    stub = root / "stub-pre-commit"
    stub.write_text(STUB)
    stub.chmod(0o755)
    return stub


def run_make(
    repo: Path, *args: str, env: Mapping[str, str] | None = None, timeout: int = 60
) -> subprocess.CompletedProcess[str]:
    """Run the make of this machine in a repo. On macOS it is make 3.81."""
    return subprocess.run(
        ["make", *args],
        cwd=repo,
        env={**os.environ, **GIT_ENV, **(env or {})},
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def make_project(tmp_path: Path) -> Path:
    """A repo with the Makefile of the template and one committed file."""
    repo = make_repo(tmp_path / "project")
    (repo / "Makefile").write_text(MAKEFILE.read_text())
    (repo / "a.py").write_text("x = 1\n")
    commit_all(repo)
    return repo


TOOL_STUB = """#!/bin/sh
# A stand-in for a tool. It logs its arguments, one call on each line. It writes an image ID to the
# file after --iidfile, like `docker build`, but not when it fails. It fails when STUB_FAIL holds
# "<tool> <first word>".
echo "$*" >> "$0.log"
case " $STUB_FAIL " in *" $(basename "$0") $1 "*) exit 1 ;; esac
prev=
for arg; do
    [ "$prev" = --iidfile ] && echo sha256:fake > "$arg"
    prev=$arg
done
exit 0
"""


def stub_tools(root: Path, *names: str) -> Path:
    """Put a logging stand-in for each tool in a folder. Return the folder."""
    bin_dir = root / "stub-bin"
    bin_dir.mkdir(exist_ok=True)
    for name in names:
        tool = bin_dir / name
        tool.write_text(TOOL_STUB)
        tool.chmod(0o755)
    return bin_dir


def tool_calls(bin_dir: Path, name: str) -> list[str]:
    """The arguments of each call of a stand-in, one string for each call."""
    log = bin_dir / f"{name}.log"
    return log.read_text().splitlines() if log.exists() else []


def run_make_with_stubs(
    repo: Path, bin_dir: Path, *args: str, fail: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run make with the stand-ins first on PATH. `fail` is a value for STUB_FAIL."""
    path = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    return run_make(repo, *args, env={"PATH": path, "STUB_FAIL": fail})


# A small uv project for the python language set. It has a flat module, a test folder and a
# second `conftest.py` in a sub folder, which mypy reads as a duplicate module by default.
PYPROJECT = """[project]
name = "scratch"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = []

[dependency-groups]
dev = ["mypy>=2.4,<3", "pytest>=9.2,<10", "pytest-cov>=7,<8", "ruff>=0.17,<0.18"]

[tool.uv]
package = false
# Releases after this date do not exist for uv, so the same tests get the same tool versions later.
exclude-newer = "2026-11-21T00:00:00Z"

[tool.pytest.ini_options]
pythonpath = ["."]
"""
PYTHON_PROJECT = {
    "pyproject.toml": PYPROJECT,
    "app.py": "def add(a: int, b: int) -> int:\n    return a + b\n",
    "tests/conftest.py": "",
    "tests/unit/conftest.py": "",
    "tests/unit/test_app.py": (
        "from app import add\n\n\ndef test_add() -> None:\n    assert add(1, 2) == 3\n"
    ),
}


def lock(repo: Path) -> None:
    """Lock the uv project of a repo. This needs the network."""
    subprocess.run(["uv", "lock"], cwd=repo, check=True, capture_output=True, timeout=300)


def write_python_project(repo: Path) -> None:
    """Write the small uv project into a repo and lock it."""
    write_files(repo, PYTHON_PROJECT)
    lock(repo)


# --- The real tools: make, uvx pre-commit, Go and scc ---------------------------------------


def code(language: str, lines: int) -> str:
    """Source text of a language with exactly `lines` code lines."""
    return "".join(f"x{i} = {i}\n" for i in range(lines))


BIG = {"python": "big.py"}


class Project:
    """A repo with the template rendered, and committed. Tests add files and call make."""

    def __init__(self, root: Path, base: str) -> None:
        self.root = root
        self.base = base  # the first commit, which each test starts from

    def write(self, name: str, text: str, executable: bool = False) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if executable:
            path.chmod(0o755)

    def make(
        self, *args: str, env: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        # A cold cache downloads Go and builds scc on the first run.
        return run_make(self.root, *args, env=env, timeout=900)

    def pre_commit(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run the pre-commit command of the Makefile, with its pins."""
        probe = subprocess.run(
            ["make", "-s", "-f", "Makefile", "-f", "-", "show"],
            input="show:\n\t@echo $(PRE_COMMIT)\n",
            cwd=self.root,
            capture_output=True,
            text=True,
            check=True,
        )
        return subprocess.run(
            [*probe.stdout.split(), *args],
            cwd=self.root,
            env={**os.environ, **GIT_ENV},
            capture_output=True,
            text=True,
            check=False,
            timeout=900,
        )

    def length(self, *files: str) -> subprocess.CompletedProcess[str]:
        return self.pre_commit("run", "length", "--verbose", "--files", *files)

    def reset(self) -> None:
        git(self.root, "reset", "-q", "--hard", self.base)
        git(self.root, "clean", "-fdxq")
        for hook in ("pre-commit", "commit-msg"):
            (self.root / ".git" / "hooks" / hook).unlink(missing_ok=True)


class Projects:
    """Render the template once for each set of languages, and hand the repos out."""

    def __init__(self, template: FixtureTemplate, root: Path) -> None:
        self.template = template
        self.root = root
        self.made: dict[str, Project] = {}

    def get(self, name: str) -> Project:
        if name not in self.made:
            repo = make_repo(self.root / name)
            render(self.template.path, repo, LANGUAGE_SETS[name])
            if "python" in LANGUAGE_SETS[name]:
                write_python_project(repo)
            commit_all(repo)
            self.made[name] = Project(repo, git(repo, "rev-parse", "HEAD").strip())
        return self.made[name]


# --- Rules for the workflows and the required checks ---------------------------------------

PINNED = re.compile(r"^(?:[^@\s]+@[0-9a-f]{40}|docker://\S+@sha256:[0-9a-f]{64})$")
NEEDED_TYPES = {"opened", "synchronize", "reopened"}
FILTERS = ("paths", "paths-ignore", "branches", "branches-ignore")


def triggers_of(workflow: dict[Any, Any]) -> dict[str, Any]:
    """The `on:` of a workflow as a mapping. PyYAML reads the key `on` as True."""
    on = workflow.get(True, workflow.get("on"))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return dict.fromkeys(on)
    return dict(on or {})


def unpinned(job: dict[str, Any]) -> list[str]:
    """The `uses:` values of a job and its steps that are not a full commit SHA."""
    uses = [job["uses"]] if "uses" in job else []
    uses += [step["uses"] for step in job.get("steps", []) if "uses" in step]
    return [use for use in uses if not use.startswith("./") and not PINNED.match(use)]


def job_problems(name: str, job: dict[str, Any]) -> list[str]:
    """What is wrong with one required job itself."""
    problems = []
    strategy = job.get("strategy") or {}
    if isinstance(strategy, str) or strategy.get("matrix"):  # a string is an expression
        problems.append(f"required job {name} uses a matrix")
    if "uses" in job:
        problems.append(f"required job {name} uses a reusable workflow")
    if "if" in job:  # GitHub counts a skipped job as a success for a required check
        problems.append(f"required job {name} has an if condition")
    if job.get("continue-on-error"):
        problems.append(f"required job {name} has continue-on-error")
    return problems


def trigger_problems(name: str, triggers: dict[str, Any]) -> list[str]:
    """What is wrong with the triggers of the workflow that holds a required job."""
    if "pull_request" not in triggers:
        return [f"required job {name} has no pull_request trigger"]
    pull_request = triggers["pull_request"] or {}
    problems = [
        f"required job {name}: pull_request has a {key} filter"
        for key in FILTERS
        if key in pull_request
    ]
    types = pull_request.get("types")
    types = [types] if isinstance(types, str) else types
    if types is not None and (missing := NEEDED_TYPES - set(types)):
        problems.append(
            f"required job {name}: pull_request types lack {', '.join(sorted(missing))}"
        )
    return problems


class UniqueKeyLoader(yaml.SafeLoader):
    """A SafeLoader that fails on a mapping key given twice. PyYAML keeps the last one, but GitHub
    rejects the whole workflow."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys = [key.value for key, _ in node.value if isinstance(key, yaml.ScalarNode)]
        twice = sorted({key for key in keys if keys.count(key) > 1})
        if twice:
            raise yaml.constructor.ConstructorError(None, None, f"key used twice: {twice[0]}")
        return super().construct_mapping(node, deep)


def workflow_problems(files: Mapping[str, str], required: Sequence[str]) -> list[str]:
    """Rules for the workflows of a repo and the check names that its ruleset requires.

    For all jobs: a job name is unique across the files, and each action is pinned to a full
    commit SHA. For each required job and its workflow: no matrix (a `strategy` given as an
    expression counts as one), no reusable workflow, no `if` condition (GitHub counts a skipped
    job as a success) and no `continue-on-error` (a failing job must fail the check). The
    workflow has a `pull_request` trigger
    with no path or branch filter, and `types` (when given) that run on a new commit. The required
    names must match job names, and the list must not be empty.

    Limits: it does not check that a language job name starts with the language name, and it sees
    only the files that it gets.
    """
    problems = [] if required else ["no required checks"]
    jobs: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for file, text in files.items():
        try:
            workflow = yaml.load(text, Loader=UniqueKeyLoader)
        except yaml.constructor.ConstructorError as error:
            return [f"{file}: {error.problem}"]
        triggers = triggers_of(workflow)
        for job_id, job in workflow["jobs"].items():
            jobs.setdefault(job.get("name", job_id), []).append((job, triggers))
    for name, found in jobs.items():
        if len(found) > 1:
            problems.append(f"job name used twice: {name}")
        for job, _ in found:
            problems += [f"action not pinned to a full SHA: {use}" for use in unpinned(job)]
    for name in required:
        if name not in jobs:
            problems.append(f"required check without a job: {name}")
        for job, triggers in jobs.get(name, []):
            problems += job_problems(name, job) + trigger_problems(name, triggers)
    return problems
