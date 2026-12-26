"""check-exempt-shrinks: an exempt list can only shrink. These tests use real git and no network."""

import os
import subprocess
from pathlib import Path

import pytest
from conftest import GIT_ENV, REPO_ROOT, commit_all, git, make_repo

SCRIPT = REPO_ROOT / "template" / "scripts" / "check-exempt-shrinks"
LIST = ".file-length-exempt"
ZEROS = "0" * 40
UNKNOWN = "1234567890abcdef1234567890abcdef12345678"


def run(repo: Path, base: str, *rest: str) -> subprocess.CompletedProcess[str]:
    """Run the script in a repo. It gets the base and the list name, unless `rest` replaces them."""
    return subprocess.run(
        ["sh", str(SCRIPT), base, *(rest or (LIST,))],
        cwd=repo,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )


def base_commit(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repo whose first commit has a list of two entries."""
    path = make_repo(tmp_path / "repo")
    (path / LIST).write_text("# Old files.\nold/a.py\nold/b.py\n")
    commit_all(path, "chore: add the list")
    return path


def test_no_base_passes_and_says_so(repo: Path) -> None:
    # A push of a new branch has no `before` commit.
    (repo / LIST).write_text("old/a.py\nnew.py\n")

    result = run(repo, "")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "no base commit" in result.stdout


def test_a_base_of_zeros_passes_and_says_so(repo: Path) -> None:
    (repo / LIST).write_text("old/a.py\nnew.py\n")

    result = run(repo, ZEROS)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "no base commit" in result.stdout


def test_a_base_that_is_not_in_the_clone_fails(repo: Path) -> None:
    # A shallow clone, or a commit that a force-push removed, must not pass in silence.
    result = run(repo, UNKNOWN)

    assert result.returncode == 1
    assert f"{UNKNOWN}: not a commit in this clone" in result.stdout
    assert "shallow" in result.stdout
    assert "force-push" in result.stdout


def test_a_base_that_looks_like_an_option_is_a_usage_error(repo: Path) -> None:
    result = run(repo, "--help")

    assert result.returncode == 2
    assert "usage" in result.stderr


def test_a_base_with_no_list_passes_even_when_the_change_adds_entries(repo: Path) -> None:
    git(repo, "rm", "-q", LIST)
    commit_all(repo, "chore: delete the list")
    base = base_commit(repo)
    (repo / LIST).write_text("new.py\nother.py\n")
    commit_all(repo, "chore: create the list")

    result = run(repo, base)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "creates it" in result.stdout


def test_no_list_in_the_base_or_the_change_passes_and_does_not_say_it_creates_one(
    repo: Path,
) -> None:
    git(repo, "rm", "-q", LIST)
    commit_all(repo, "chore: delete the list")

    result = run(repo, base_commit(repo))

    assert result.returncode == 0, result.stdout + result.stderr
    assert "nothing to compare" in result.stdout
    assert "creates it" not in result.stdout


def test_an_unchanged_list_passes(repo: Path) -> None:
    base = base_commit(repo)
    (repo / "other.txt").write_text("x\n")
    commit_all(repo, "feat: add a file")

    result = run(repo, base)

    assert result.returncode == 0, result.stdout + result.stderr


def test_a_removed_entry_passes(repo: Path) -> None:
    base = base_commit(repo)
    (repo / LIST).write_text("# Old files.\nold/a.py\n")
    commit_all(repo, "refactor: split old/b.py")

    result = run(repo, base)

    assert result.returncode == 0, result.stdout + result.stderr


def test_a_deleted_list_passes(repo: Path) -> None:
    base = base_commit(repo)
    git(repo, "rm", "-q", LIST)
    commit_all(repo, "refactor: split the last old files")

    result = run(repo, base)

    assert result.returncode == 0, result.stdout + result.stderr


def test_an_added_entry_fails_and_names_only_the_new_entry(repo: Path) -> None:
    base = base_commit(repo)
    (repo / LIST).write_text("# Old files.\nold/a.py\nold/b.py\nnew/c.py\n")
    commit_all(repo, "feat: add a long file")

    result = run(repo, base)

    assert result.returncode == 1
    assert f"new/c.py: added to {LIST}. The list can only shrink." in result.stdout
    assert "old/a.py" not in result.stdout


def test_an_entry_that_only_changes_its_spelling_is_not_new(repo: Path) -> None:
    base = base_commit(repo)
    (repo / LIST).write_text("# Moved comment.\n\n  ./old/a.py  \nold/b.py\n")
    commit_all(repo, "chore: tidy the list")

    result = run(repo, base)

    assert result.returncode == 0, result.stdout + result.stderr


def test_a_swapped_entry_fails(repo: Path) -> None:
    # One entry out and one in leaves the list the same size, and it is still an addition.
    base = base_commit(repo)
    (repo / LIST).write_text("old/a.py\nnew/c.py\n")
    commit_all(repo, "feat: swap an entry")

    result = run(repo, base)

    assert result.returncode == 1
    assert "new/c.py: added" in result.stdout


def test_an_uncommitted_change_counts_and_a_ref_works_as_a_base(repo: Path) -> None:
    (repo / LIST).write_text("old/a.py\nold/b.py\nnew/c.py\n")

    result = run(repo, "HEAD")

    assert result.returncode == 1
    assert "new/c.py: added" in result.stdout


def test_an_entry_that_starts_with_a_dash_is_read_as_a_name(repo: Path) -> None:
    base = base_commit(repo)
    (repo / LIST).write_text("old/a.py\nold/b.py\n-x\n")
    commit_all(repo, "feat: add a file with a dash")

    result = run(repo, base)

    assert result.returncode == 1
    assert "-x: added" in result.stdout


def test_the_script_needs_two_arguments(repo: Path) -> None:
    result = subprocess.run(
        ["sh", str(SCRIPT), "HEAD"],
        cwd=repo,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "usage" in result.stderr
