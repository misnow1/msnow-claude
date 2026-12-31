"""Copier renders the template, and `copier update` keeps what a project changed."""

from pathlib import Path

import copier
import pytest
import yaml
from conftest import REPO_ROOT, FixtureTemplate, commit_all, git, make_repo, render
from copier.errors import UserMessageError
from pipeline_support import ANY_LANGUAGE_FILES, PYTHON_FILES

COMMON_FILES = {
    ".claude/settings.json",
    ".copier-answers.yml",
    ".file-length-exempt",
    ".github/dependabot.yml",
    ".github/workflows/pull-request.yml",
    ".github/workflows/shared.yml",
    ".markdownlint-cli2.yaml",
    ".pre-commit-config.yaml",
    ".prose-lint-exempt",
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    "Makefile",
    "docs/agents/domain.md",
    "docs/agents/issue-tracker.md",
    "docs/agents/triage-labels.md",
    "scripts/check-exempt-shrinks",
    "scripts/check-file-length",
    "scripts/check-prose",
    "scripts/dependabot-patch-only",
    "scripts/github-settings",
    "scripts/lychee",
    "scripts/ste-lint",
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
    [
        ([], COMMON_FILES),
        (["python"], COMMON_FILES | ANY_LANGUAGE_FILES | PYTHON_FILES),
    ],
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


def test_the_message_after_an_update_says_when_to_run_the_settings_script() -> None:
    config = yaml.safe_load((REPO_ROOT / "copier.yml").read_text())
    message = " ".join(config["_message_after_update"].split())

    # An update can change the required checks with no change to the languages, so the text itself
    # holds the condition. The script must run before the merge, or the ruleset waits for a check
    # that no workflow reports.
    assert "changes `REQUIRED_CHECKS` in `scripts/github-settings`" in message
    assert "from the update branch before the merge" in message
    assert "sh scripts/github-settings --repo OWNER/NAME" in message
    # A closed update pull request must not leave the ruleset ahead of the default branch.
    assert "without a merge" in message
    assert "from the default branch" in message


def test_the_exempt_list_says_that_ci_checks_it_only_in_a_repo_with_a_language() -> None:
    text = (REPO_ROOT / "template" / ".file-length-exempt").read_text()

    # With no language the template writes no file-length workflow, so no CI job runs the check.
    assert "# - In a repo with a language, CI fails a pull request that adds a line.\n" in text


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


def test_a_plain_update_from_a_head_render_needs_a_tag_newer_than_v0_1_0(
    released: FixtureTemplate, tmp_path: Path
) -> None:
    for number in (1, 2):
        commit_all(released.path, f"feat: change {number}")
    target = make_repo(tmp_path / "repo")
    render(released.path, target, ["python"])
    commit_all(target, "chore: render the template")

    # HEAD is two commits past v0.1.0, so the newest tag is older than the render.
    with pytest.raises(UserMessageError, match="downgrading"):
        copier.run_update(target, defaults=True, overwrite=True, quiet=True)

    released.release("v0.2.0")
    copier.run_update(target, defaults=True, overwrite=True, quiet=True)

    answers = yaml.safe_load((target / ".copier-answers.yml").read_text())
    assert answers["_commit"] == "v0.2.0"
