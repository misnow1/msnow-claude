"""Copier renders the template, and `copier update` keeps what a project changed."""

from pathlib import Path

import copier
import pytest
import yaml
from conftest import FixtureTemplate, commit_all, git, make_repo, render
from pipeline_support import PYTHON_FILES

COMMON_FILES = {
    ".claude/settings.json",
    ".copier-answers.yml",
    ".file-length-exempt",
    ".github/dependabot.yml",
    ".github/workflows/shared.yml",
    ".markdownlint-cli2.yaml",
    ".pre-commit-config.yaml",
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    "Makefile",
    "docs/agents/domain.md",
    "docs/agents/issue-tracker.md",
    "docs/agents/triage-labels.md",
    "scripts/check-exempt-shrinks",
    "scripts/check-file-length",
    "scripts/dependabot-patch-only",
    "scripts/github-settings",
    "scripts/lychee",
}
AUTOMERGE_FILES = {
    "native": {".github/workflows/dependabot-auto-merge.yml"},
    "sweep": {".github/workflows/automerge.yml"},
}


def written_files(target: Path) -> set[str]:
    return {
        str(path.relative_to(target))
        for path in target.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(target).parts
    }


@pytest.mark.parametrize(
    ("languages", "expected"),
    [([], COMMON_FILES), (["python"], COMMON_FILES | PYTHON_FILES)],
    ids=["no language", "python"],
)
@pytest.mark.parametrize("automerge", ["native", "sweep"])
def test_copy_writes_exactly_the_template_files(
    released: FixtureTemplate,
    tmp_path: Path,
    languages: list[str],
    expected: set[str],
    automerge: str,
) -> None:
    target = make_repo(tmp_path / "repo")

    render(released.path, target, languages, automerge)

    assert written_files(target) == expected | AUTOMERGE_FILES[automerge]
    answers = yaml.safe_load((target / ".copier-answers.yml").read_text())
    assert answers["languages"] == languages
    assert answers["_commit"] == "v0.1.0"


def test_a_user_edit_survives_copier_update(released: FixtureTemplate, tmp_path: Path) -> None:
    target = make_repo(tmp_path / "repo")
    render(released.path, target, ["python"])
    commit_all(target, "chore: render the template")
    makefile = target / "Makefile"
    makefile.write_text(makefile.read_text() + "\nmine:\n\t@echo mine\n")
    commit_all(target, "feat: add a target")
    template_makefile = released.path / "template" / "Makefile"
    released.release(
        "v0.2.0",
        {
            "template/Makefile": template_makefile.read_text().replace(
                "# Each language adds", "# Every language adds"
            )
        },
    )

    copier.run_update(target, defaults=True, overwrite=True, quiet=True)

    text = makefile.read_text()
    assert "Every language adds" in text
    assert "mine:\n\t@echo mine" in text
    assert "<<<<<<<" not in text


def test_a_second_update_changes_nothing(released: FixtureTemplate, tmp_path: Path) -> None:
    target = make_repo(tmp_path / "repo")
    render(released.path, target, ["python"])
    commit_all(target, "chore: render the template")
    released.release("v0.2.0", {"template/scripts/new-file": "echo new\n"})
    copier.run_update(target, defaults=True, overwrite=True, quiet=True)
    assert (target / "scripts" / "new-file").is_file()  # the first update reached v0.2.0
    commit_all(target, "chore: update the template")

    copier.run_update(target, defaults=True, overwrite=True, quiet=True)

    assert git(target, "status", "--porcelain") == ""
