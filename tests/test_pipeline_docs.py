"""The docs checks, run for real: markdownlint-cli2 and lychee through pre-commit and make.

These tests carry the `network` marker, because the first run downloads Node, the packages of
markdownlint-cli2 and the lychee binary. lychee itself runs with `--offline` and reaches no host.
"""

import os
import subprocess
from collections.abc import Callable, Iterator

import pytest
from conftest import GIT_ENV, FixtureTemplate, git
from pipeline_support import Project, Projects


@pytest.fixture(scope="module")
def projects(tmp_path_factory: pytest.TempPathFactory) -> Projects:
    template = FixtureTemplate(tmp_path_factory.mktemp("template") / "src")
    template.release("v0.1.0")
    return Projects(template, tmp_path_factory.mktemp("projects"))


@pytest.fixture
def project(projects: Projects) -> Iterator[Callable[[str], Project]]:
    """Hand out a repo by language set. Each repo is reset to its first commit after the test."""
    handed: list[Project] = []

    def get(name: str) -> Project:
        handed.append(projects.get(name))
        return handed[-1]

    yield get
    for each in handed:
        each.reset()


@pytest.mark.network
@pytest.mark.parametrize("name", ["none", "python"])
@pytest.mark.parametrize("target", ["markdownlint", "links", "prose"])
def test_a_rendered_repo_passes_each_docs_check(
    project: Callable[[str], Project], name: str, target: str
) -> None:
    result = project(name).make(target)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
def test_markdownlint_fails_a_bare_url_and_names_the_file_and_the_rule(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.write("bad.md", "# Bad\n\nSee https://example.com/page for more.\n")  # not committed

    result = repo.make("markdownlint")

    assert result.returncode != 0
    assert "bad.md" in result.stdout + result.stderr
    assert "MD034" in result.stdout + result.stderr


@pytest.mark.network
def test_markdownlint_passes_a_url_in_a_link_in_angle_brackets_and_in_code(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.write(
        "good.md",
        "# Good\n\n[page](https://example.com/page), <https://example.com/b> and `https://example.com/c`.\n",
    )

    result = repo.make("markdownlint")

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
def test_markdownlint_checks_no_rule_but_md034(project: Callable[[str], Project]) -> None:
    repo = project("none")
    # No heading first (MD041), a heading level that jumps (MD001), trailing spaces (MD009) and a
    # very long line (MD013).
    repo.write("loose.md", "text first   \n\n### Deep\n\n" + "word " * 100 + "\n")

    result = repo.make("markdownlint")

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
def test_links_fails_a_broken_relative_link_and_names_the_file_and_the_target(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.write("broken.md", "# Broken\n\n[gone](docs/missing.md)\n")

    result = repo.make("links")

    assert result.returncode != 0
    assert "broken.md" in result.stdout + result.stderr
    assert "missing.md" in result.stdout + result.stderr


@pytest.mark.network
def test_links_passes_a_relative_link_a_root_relative_link_and_an_external_link_offline(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.write("docs/target.md", "# Target\n")
    repo.write(
        "good.md",
        "# Good\n\n[relative](docs/target.md), [root](/docs/target.md) and "
        "[external](https://unreachable.invalid/page).\n",
    )

    result = repo.make("links")

    # The external host does not exist. The check passes, because it reaches no host.
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
def test_a_commit_of_a_markdown_file_with_a_bare_url_and_a_broken_link_is_blocked(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.make("hooks")
    repo.write("bad.md", "# Bad\n\nSee https://example.com/page and [gone](missing.md).\n")
    git(repo.root, "add", "bad.md")

    commit = subprocess.run(
        ["git", "commit", "-q", "-m", "docs: add a bad file"],
        cwd=repo.root,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )

    output = commit.stdout + commit.stderr
    assert commit.returncode != 0
    assert "MD034" in output
    assert "missing.md" in output


@pytest.mark.network
def test_links_leaves_a_symlink_to_a_markdown_file_alone(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.write("docs/target.md", "# Target\n")
    repo.write("top.md", "# Top\n\n[target](docs/target.md)\n")
    # pre-commit passes only regular files to a hook by default, so it skips both symlinks. If
    # lychee got docs/index.md, it would resolve the link of top.md from docs/, find no
    # docs/docs/target.md, and fail. For the dangling link, it would stop with an error.
    (repo.root / "docs" / "index.md").symlink_to("../top.md")
    (repo.root / "docs" / "dangling.md").symlink_to("../nothing.md")

    result = repo.make("links")

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
@pytest.mark.parametrize("target", ["markdownlint", "links", "prose"])
def test_a_docs_check_leaves_a_vendored_folder_alone(
    project: Callable[[str], Project], target: str
) -> None:
    repo = project("none")
    bad = "# Lib\n\nSee https://example.com and [x](docs/gone.md); then stop.\n"
    repo.write("vendor/lib/README.md", bad)
    repo.write("third_party/README.md", bad)
    repo.write("node_modules/pkg/README.md", bad)

    result = repo.make(target)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
def test_prose_fails_a_hard_finding_and_names_the_file_and_the_rule(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.write("bad.md", "# Bad\n\nRun it; then stop.\n")  # not committed

    result = repo.make("prose")

    assert result.returncode != 0
    assert "bad.md" in result.stdout + result.stderr
    assert "semicolon" in result.stdout + result.stderr


@pytest.mark.network
def test_prose_passes_an_advisory_finding(project: Callable[[str], Project]) -> None:
    repo = project("none")
    repo.write("soft.md", "# Soft\n\nThe tool was run by the team.\n")

    result = repo.make("prose")

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
def test_prose_passes_a_file_on_the_exempt_list_and_fails_it_after_the_fix(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.write("old.md", "# Old\n\nRun it; then stop.\n")
    repo.write(".prose-lint-exempt", "# Old files.\nold.md\n")

    listed = repo.make("prose")
    repo.write("old.md", "# Old\n\nRun it. Then stop.\n")
    fixed = repo.make("prose")

    assert listed.returncode == 0, listed.stdout + listed.stderr
    assert fixed.returncode != 0
    assert "old.md: no hard finding. Remove its line from .prose-lint-exempt" in fixed.stdout


@pytest.mark.network
def test_a_commit_of_a_markdown_file_with_a_hard_finding_is_blocked(
    project: Callable[[str], Project],
) -> None:
    repo = project("none")
    repo.make("hooks")
    repo.write("bad.md", "# Bad\n\nRun it; then stop.\n")
    git(repo.root, "add", "bad.md")

    commit = subprocess.run(
        ["git", "commit", "-q", "-m", "docs: add a bad file"],
        cwd=repo.root,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )

    output = commit.stdout + commit.stderr
    assert commit.returncode != 0
    assert "bad.md" in output
    assert "semicolon" in output
