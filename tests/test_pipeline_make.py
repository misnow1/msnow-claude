"""The Makefile of the template, run with the make of this machine and a stand-in pre-commit."""

import shutil
from pathlib import Path

from conftest import REPO_ROOT, commit_all, git, make_repo
from pipeline_support import MAKEFILE, make_project, run_make, stub_pre_commit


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


def test_length_gives_pre_commit_the_files_that_git_does_not_ignore(tmp_path: Path) -> None:
    repo = make_project(tmp_path)
    (repo / ".gitignore").write_text("ignored.py\n")
    commit_all(repo)
    for name in ["new.py", "sp ace.py", "sub/dir/x.go", "ignored.py", "-o"]:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("x = 1\n")
    stub = stub_pre_commit(tmp_path)

    result = run_make(repo, "length", f"PRE_COMMIT={stub}")

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[:3] == ["run", "length", "--files"]
    # Tracked and untracked files. A new file is checked before its commit. Each path starts
    # with `./`, so pre-commit never reads a name such as `-o` as an option.
    assert set(lines[3:]) == {
        "./.gitignore", "./Makefile", "./a.py", "./new.py", "./sp ace.py", "./sub/dir/x.go", "./-o",
    }  # fmt: skip


def test_length_with_no_files_does_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "empty")
    (repo / "Makefile").write_text(MAKEFILE.read_text())
    (repo / ".git" / "info" / "exclude").write_text("*\n")
    stub = stub_pre_commit(tmp_path)

    result = run_make(repo, "length", f"PRE_COMMIT={stub}")

    assert result.returncode == 0, result.stderr
    assert "no files" in result.stdout
    assert not (tmp_path / "stub-pre-commit.log").exists()  # pre-commit did not run


def test_length_fails_outside_a_git_repo(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "Makefile").write_text(MAKEFILE.read_text())

    result = run_make(
        plain,
        "length",
        f"PRE_COMMIT={stub_pre_commit(tmp_path)}",
        env={"GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )

    assert result.returncode != 0
    assert "not a git repository" in result.stderr
    assert not (tmp_path / "stub-pre-commit.log").exists()


def test_length_fails_when_pre_commit_fails(tmp_path: Path) -> None:
    repo = make_project(tmp_path)

    result = run_make(repo, "length", "PRE_COMMIT=false")

    assert result.returncode != 0


def exempt_project(tmp_path: Path) -> tuple[Path, str]:
    """A project with the exempt-list script and a committed list. Return it and the base commit."""
    repo = make_project(tmp_path)
    (repo / "scripts").mkdir()
    shutil.copy(
        REPO_ROOT / "template" / "scripts" / "check-exempt-shrinks",
        repo / "scripts" / "check-exempt-shrinks",
    )
    (repo / ".file-length-exempt").write_text("old.py\n")
    commit_all(repo, "chore: add the list")
    return repo, git(repo, "rev-parse", "HEAD").strip()


def test_exempt_shrinks_fails_when_a_change_adds_an_entry(tmp_path: Path) -> None:
    repo, base = exempt_project(tmp_path)
    (repo / ".file-length-exempt").write_text("old.py\nnew.py\n")

    from_argument = run_make(repo, "exempt-shrinks", f"BASE={base}")
    from_environment = run_make(repo, "exempt-shrinks", env={"BASE": base})

    for result in (from_argument, from_environment):
        assert result.returncode != 0
        assert "new.py: added to .file-length-exempt" in result.stdout


def test_exempt_shrinks_passes_for_an_unchanged_list_and_with_no_base(tmp_path: Path) -> None:
    repo, base = exempt_project(tmp_path)

    unchanged = run_make(repo, "exempt-shrinks", f"BASE={base}")
    (repo / ".file-length-exempt").write_text("old.py\nnew.py\n")
    no_base = run_make(repo, "exempt-shrinks")

    assert unchanged.returncode == 0, unchanged.stdout + unchanged.stderr
    assert no_base.returncode == 0, no_base.stdout + no_base.stderr
    assert "no base commit" in no_base.stdout


def test_exempt_shrinks_does_not_use_a_base_as_shell_text(tmp_path: Path) -> None:
    repo, _ = exempt_project(tmp_path)

    result = run_make(repo, "exempt-shrinks", env={"BASE": 'x"; touch pwned; "'})

    assert result.returncode != 0
    assert not (repo / "pwned").exists()


def test_check_does_not_run_exempt_shrinks(tmp_path: Path) -> None:
    # It needs a base commit, which only CI has. A local `make check` would have nothing to compare.
    repo, _ = exempt_project(tmp_path)

    result = run_make(repo, "-n", "check", f"PRE_COMMIT={stub_pre_commit(tmp_path)}")

    assert result.returncode == 0, result.stderr
    assert "check-exempt-shrinks" not in result.stdout
