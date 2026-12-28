"""The Makefile of the template, run with the make of this machine and a stand-in pre-commit."""

import re
import shutil
from pathlib import Path

import pytest
from conftest import REPO_ROOT, FixtureTemplate, commit_all, git, make_repo
from pipeline_support import (
    MAKEFILE,
    make_project,
    rendered_repo,
    run_make,
    run_make_with_stubs,
    stub_pre_commit,
    stub_tools,
    tool_calls,
)


def test_check_runs_the_targets_that_each_language_file_adds(tmp_path: Path) -> None:
    repo = make_project(tmp_path)
    (repo / "make").mkdir()
    (repo / "make" / "b.mk").write_text(
        ".PHONY: beta\nbeta:\n\t@echo beta ran\nCHECK_TARGETS += beta\n"
    )
    (repo / "make" / "a.mk").write_text(
        ".PHONY: alpha\nalpha:\n\t@echo alpha ran\nCHECK_TARGETS += alpha\n"
    )
    stub = stub_pre_commit(tmp_path)

    result = run_make(repo, "check", f"PRE_COMMIT={stub}")

    assert result.returncode == 0, result.stderr
    ran = [line for line in result.stdout.splitlines() if line.endswith(" ran")]
    assert ran == ["alpha ran", "beta ran"]
    assert "--files" in result.stdout  # the shared length target ran too


def test_check_fails_when_a_language_target_fails(tmp_path: Path) -> None:
    repo = make_project(tmp_path)
    (repo / "make").mkdir()
    (repo / "make" / "bad.mk").write_text(".PHONY: bad\nbad:\n\t@false\nCHECK_TARGETS += bad\n")

    result = run_make(repo, "check", f"PRE_COMMIT={stub_pre_commit(tmp_path)}")

    assert result.returncode != 0


# The targets that run one pre-commit hook with each file that git does not ignore. Each target
# is the id or the alias of its hook.
HOOK_TARGETS = ["length", "markdownlint", "links", "prose"]


def test_check_runs_the_hooks_of_the_length_and_docs_checks(tmp_path: Path) -> None:
    repo = make_project(tmp_path)

    result = run_make(repo, "check", f"PRE_COMMIT={stub_pre_commit(tmp_path)}")

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    ran = [lines[i + 1] for i, line in enumerate(lines) if line == "run"]
    assert sorted(ran) == sorted(HOOK_TARGETS)


@pytest.mark.parametrize("target", HOOK_TARGETS)
def test_a_hook_target_gives_pre_commit_the_files_that_git_does_not_ignore(
    tmp_path: Path, target: str
) -> None:
    repo = make_project(tmp_path)
    (repo / ".gitignore").write_text("ignored.py\n")
    commit_all(repo)
    for name in ["new.py", "sp ace.py", "sub/dir/x.go", "ignored.py", "-o"]:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("x = 1\n")
    stub = stub_pre_commit(tmp_path)

    result = run_make(repo, target, f"PRE_COMMIT={stub}")

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[:3] == ["run", target, "--files"]
    # Tracked and untracked files. A new file is checked before its commit. Each path starts
    # with `./`, so pre-commit never reads a name such as `-o` as an option.
    assert set(lines[3:]) == {
        "./.gitignore", "./Makefile", "./a.py", "./new.py", "./sp ace.py", "./sub/dir/x.go", "./-o",
    }  # fmt: skip


@pytest.mark.parametrize("target", HOOK_TARGETS)
def test_a_hook_target_with_no_files_does_nothing_and_says_which_target(
    tmp_path: Path, target: str
) -> None:
    repo = make_repo(tmp_path / "empty")
    (repo / "Makefile").write_text(MAKEFILE.read_text())
    (repo / ".git" / "info" / "exclude").write_text("*\n")
    stub = stub_pre_commit(tmp_path)

    result = run_make(repo, target, f"PRE_COMMIT={stub}")

    assert result.returncode == 0, result.stderr
    assert f"{target}: no files" in result.stdout
    assert not (tmp_path / "stub-pre-commit.log").exists()  # pre-commit did not run


@pytest.mark.parametrize("target", HOOK_TARGETS)
def test_a_hook_target_fails_outside_a_git_repo(tmp_path: Path, target: str) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "Makefile").write_text(MAKEFILE.read_text())

    result = run_make(
        plain,
        target,
        f"PRE_COMMIT={stub_pre_commit(tmp_path)}",
        env={"GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )

    assert result.returncode != 0
    assert "not a git repository" in result.stderr
    assert not (tmp_path / "stub-pre-commit.log").exists()


@pytest.mark.parametrize("target", HOOK_TARGETS)
def test_a_hook_target_fails_when_pre_commit_fails(tmp_path: Path, target: str) -> None:
    repo = make_project(tmp_path)

    result = run_make(repo, target, "PRE_COMMIT=false")

    assert result.returncode != 0


# The exempt lists that `make exempt-shrinks` can check, and the arguments that pick each one. The
# length list is the default. CI picks the prose list with EXEMPT_LIST.
LENGTH_LIST = ".file-length-exempt"
PROSE_LIST = ".prose-lint-exempt"
LISTS = pytest.mark.parametrize(
    ("name", "pick"),
    [(LENGTH_LIST, []), (PROSE_LIST, [f"EXEMPT_LIST={PROSE_LIST}"])],
    ids=["length", "prose"],
)


def exempt_project(tmp_path: Path) -> tuple[Path, str]:
    """A project with the exempt-list script and two committed lists. Return it and the base."""
    repo = make_project(tmp_path)
    (repo / "scripts").mkdir()
    shutil.copy(
        REPO_ROOT / "template" / "scripts" / "check-exempt-shrinks",
        repo / "scripts" / "check-exempt-shrinks",
    )
    (repo / LENGTH_LIST).write_text("old.py\n")
    (repo / PROSE_LIST).write_text("old.md\n")
    commit_all(repo, "chore: add the lists")
    return repo, git(repo, "rev-parse", "HEAD").strip()


@LISTS
def test_exempt_shrinks_fails_when_a_change_adds_an_entry(
    tmp_path: Path, name: str, pick: list[str]
) -> None:
    repo, base = exempt_project(tmp_path)
    (repo / name).write_text((repo / name).read_text() + "new.x\n")

    from_argument = run_make(repo, "exempt-shrinks", f"BASE={base}", *pick)
    from_environment = run_make(
        repo, "exempt-shrinks", env={"BASE": base, **dict(a.split("=") for a in pick)}
    )

    for result in (from_argument, from_environment):
        assert result.returncode != 0
        assert f"new.x: added to {name}" in result.stdout


@LISTS
def test_exempt_shrinks_passes_for_an_unchanged_or_a_shorter_list_and_with_no_base(
    tmp_path: Path, name: str, pick: list[str]
) -> None:
    repo, base = exempt_project(tmp_path)

    unchanged = run_make(repo, "exempt-shrinks", f"BASE={base}", *pick)
    (repo / name).write_text("")
    shorter = run_make(repo, "exempt-shrinks", f"BASE={base}", *pick)
    (repo / name).write_text("old.x\nnew.x\n")
    no_base = run_make(repo, "exempt-shrinks", *pick)

    assert unchanged.returncode == 0, unchanged.stdout + unchanged.stderr
    assert shorter.returncode == 0, shorter.stdout + shorter.stderr
    assert no_base.returncode == 0, no_base.stdout + no_base.stderr
    assert "no base commit" in no_base.stdout


def test_exempt_shrinks_reads_one_list_and_leaves_the_other_alone(tmp_path: Path) -> None:
    repo, base = exempt_project(tmp_path)
    (repo / LENGTH_LIST).write_text("old.py\nnew.py\n")
    (repo / PROSE_LIST).write_text("old.md\nnew.md\n")

    length = run_make(repo, "exempt-shrinks", f"BASE={base}")
    prose = run_make(repo, "exempt-shrinks", f"BASE={base}", f"EXEMPT_LIST={PROSE_LIST}")

    assert f"new.py: added to {LENGTH_LIST}" in length.stdout
    assert "new.md" not in length.stdout
    assert f"new.md: added to {PROSE_LIST}" in prose.stdout
    assert "new.py" not in prose.stdout


def test_exempt_shrinks_does_not_use_a_base_or_a_list_as_shell_text(tmp_path: Path) -> None:
    repo, base = exempt_project(tmp_path)

    in_base = run_make(repo, "exempt-shrinks", env={"BASE": 'x"; touch pwned; "'})
    in_list = run_make(
        repo, "exempt-shrinks", env={"BASE": base, "EXEMPT_LIST": 'x"; touch pwned2; "'}
    )

    assert in_base.returncode != 0
    assert not (repo / "pwned").exists()
    assert not (repo / "pwned2").exists()
    assert in_list.returncode == 0  # a list that does not exist is the same as no list


def test_check_does_not_run_exempt_shrinks(tmp_path: Path) -> None:
    # It needs a base commit, which only CI has. A local `make check` would have nothing to compare.
    repo, _ = exempt_project(tmp_path)

    result = run_make(repo, "-n", "check", f"PRE_COMMIT={stub_pre_commit(tmp_path)}")

    assert result.returncode == 0, result.stderr
    assert "check-exempt-shrinks" not in result.stdout


# --- The Python Make file, with stand-ins for uv, uvx and docker ------------------------------


def python_repo(tmp_path: Path, released: FixtureTemplate) -> tuple[Path, Path]:
    """A repo with the template rendered for Python, and the folder of stand-ins."""
    repo = rendered_repo(tmp_path, released, ["python"])
    return repo, stub_tools(tmp_path, "uv", "uvx", "docker")


def test_check_runs_the_python_checks_in_the_project_environment(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(repo, bin_dir, "check", f"PRE_COMMIT={stub_pre_commit(tmp_path)}")

    assert result.returncode == 0, result.stdout + result.stderr
    # `python -m` never falls back to a tool of the same name on PATH. `uv run` does.
    assert tool_calls(bin_dir, "uv") == [
        "run --locked python -m ruff check .",
        "run --locked python -m ruff format --check .",
        "run --locked python -m mypy",
    ]
    # The Docker test and the audit run outside `check`.
    assert tool_calls(bin_dir, "docker") == []
    assert tool_calls(bin_dir, "uvx") == []


def test_check_stops_at_the_first_python_check_that_fails(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(
        repo, bin_dir, "check", f"PRE_COMMIT={stub_pre_commit(tmp_path)}", fail="uv run"
    )

    assert result.returncode != 0
    assert tool_calls(bin_dir, "uv") == ["run --locked python -m ruff check ."]


def test_python_test_builds_the_image_and_runs_it_by_its_id(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(repo, bin_dir, "python-test")

    assert result.returncode == 0, result.stdout + result.stderr
    build, run, remove = tool_calls(bin_dir, "docker")
    assert re.fullmatch(r"build --iidfile \S+ -f Dockerfile\.test \.", build)
    assert run == "run --rm sha256:fake"
    assert remove == "rmi sha256:fake"  # no untagged image stays behind


def test_python_test_fails_when_the_tests_fail_and_still_removes_the_image(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(repo, bin_dir, "python-test", fail="docker run")

    assert result.returncode != 0
    assert tool_calls(bin_dir, "docker")[1:] == ["run --rm sha256:fake", "rmi sha256:fake"]


def test_python_test_does_not_run_an_image_when_the_build_fails(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(repo, bin_dir, "python-test", fail="docker build")

    assert result.returncode != 0
    # A failed build writes no image ID, so nothing runs and nothing is removed.
    assert [call.split()[0] for call in tool_calls(bin_dir, "docker")] == ["build"]


def test_python_audit_exports_the_lock_and_audits_that_file(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(repo, bin_dir, "python-audit")

    assert result.returncode == 0, result.stdout + result.stderr
    (export,) = tool_calls(bin_dir, "uv")
    flags = (
        "--locked --no-emit-project --no-emit-workspace --no-emit-local --no-hashes "
        "--all-extras --all-groups --quiet"
    )
    exported = re.fullmatch(rf"export {flags} -o (\S+)", export)
    assert exported, export
    (audit,) = tool_calls(bin_dir, "uvx")
    assert re.fullmatch(
        r"--python 3\.\d+ --exclude-newer \S+ pip-audit@\d+\.\d+\.\d+ --disable-pip --no-deps -r "
        + re.escape(exported[1]),
        audit,
    ), audit


def test_python_audit_fails_when_the_audit_finds_something(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(repo, bin_dir, "python-audit", fail="uvx --python")

    assert result.returncode != 0
    assert len(tool_calls(bin_dir, "uvx")) == 1


def test_python_audit_does_not_audit_when_the_export_fails(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    repo, bin_dir = python_repo(tmp_path, released)

    result = run_make_with_stubs(repo, bin_dir, "python-audit", fail="uv export")

    assert result.returncode != 0
    assert tool_calls(bin_dir, "uvx") == []
