"""Copier renders the template, and `copier update` keeps what a project changed."""

from pathlib import Path

import copier
import yaml
from conftest import FixtureTemplate, commit_all, git, make_repo, render


def test_copy_writes_exactly_the_template_files(released: FixtureTemplate, tmp_path: Path) -> None:
    target = make_repo(tmp_path / "repo")

    render(released.path, target, ["python"])

    written = {
        str(path.relative_to(target))
        for path in target.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(target).parts
    }
    assert written == {
        ".copier-answers.yml",
        ".file-length-exempt",
        ".github/workflows/shared.yml",
        ".pre-commit-config.yaml",
        "Makefile",
        "scripts/check-exempt-shrinks",
        "scripts/check-file-length",
    }
    answers = yaml.safe_load((target / ".copier-answers.yml").read_text())
    assert answers["languages"] == ["python"]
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
