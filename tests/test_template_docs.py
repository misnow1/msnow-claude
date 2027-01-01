"""The agent docs and the Claude settings that the template writes."""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest
from conftest import REPO_ROOT, FixtureTemplate
from pipeline_support import LANGUAGE_SETS, length_hook, rendered_repo

SECTIONS = [
    "Workflow",
    "Agent limits",
    "GitHub settings",
    "Update from the template",
    "Add a language",
    "Definition of done",
    "Review",
    "Writing",
    "Tests",
    "Repeatable changes",
    "Modules and limits",
]
AGENT_DOCS = [
    "docs/agents/domain.md",
    "docs/agents/issue-tracker.md",
    "docs/agents/triage-labels.md",
]
SHA = re.compile(r"^[0-9a-f]{40}$")


@dataclass
class Rendered:
    root: Path
    languages: list[str]

    def text(self, name: str) -> str:
        return (self.root / name).read_text()


@pytest.fixture(params=list(LANGUAGE_SETS))
def rendered(request: pytest.FixtureRequest, tmp_path: Path, released: FixtureTemplate) -> Rendered:
    languages = LANGUAGE_SETS[request.param]
    return Rendered(rendered_repo(tmp_path, released, languages), languages)


def section(text: str, name: str) -> str:
    match = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    assert match, f"no section {name}"
    return match.group(1)


def test_contributing_has_the_sections_in_order(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")

    assert re.findall(r"^## (.+)$", text, re.MULTILINE) == SECTIONS


def test_workflow_and_agent_limits_hold_the_rules_of_the_ticket(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")

    workflow = section(text, "Workflow")
    for phrase in ["one purpose", "revert", "separate pull requests", "`Closes #N`", "merges only"]:
        assert phrase in workflow
    limits = section(text, "Agent limits").lower()
    for phrase in ["merge", "default branch", "force push", "publish", "delete", "github settings"]:
        assert phrase in limits


def test_contributing_tells_how_to_run_the_settings_script(rendered: Rendered) -> None:
    text = section(rendered.text("CONTRIBUTING.md"), "GitHub settings")

    for phrase in ["sh scripts/github-settings", "--dry-run", "--repo", "the user"]:
        assert phrase in text
    # An update can change the required checks with no change to the languages.
    assert "changes `REQUIRED_CHECKS`" in text
    assert "from the update branch before the merge" in text
    assert "without a merge" in text


def test_contributing_lists_the_prerequisites_before_the_first_section(rendered: Rendered) -> None:
    intro = rendered.text("CONTRIBUTING.md").split("\n## ", 1)[0]

    for tool in ["`git`", "`make`", "`uv`", "`curl`", "`gh`"]:
        assert tool in intro
    assert ("Docker" in intro) == ("python" in rendered.languages)


def test_contributing_gives_the_update_command(rendered: Rendered) -> None:
    text = section(rendered.text("CONTRIBUTING.md"), "Update from the template")

    assert "uvx copier update --defaults" in text
    assert "downgrade" not in text
    # Copier overwrites and deletes files with no check for ignored files, so a clone is safer.
    assert "ignored" in text
    assert "fresh clone" in text
    assert text.index("Commit") < text.index("uvx copier update")


def test_no_template_file_and_no_readme_line_passes_vcs_ref() -> None:
    # After the tag v0.2.0, a plain command picks the right version.
    files = [p for p in (REPO_ROOT / "template").rglob("*") if p.is_file()]

    holding = [p for p in [*files, REPO_ROOT / "README.md"] if "--vcs-ref" in p.read_text()]

    assert holding == []


def test_contributing_gives_the_steps_to_add_python_in_order(rendered: Rendered) -> None:
    text = section(rendered.text("CONTRIBUTING.md"), "Add a language")

    steps = ["Create a branch", "pyproject.toml", "pytest-cov", "requires-python"]
    steps += ["Add at least one test", "uv lock", "Commit", "copier update", "make check"]
    steps += ["sh scripts/github-settings --dry-run --repo OWNER/NAME"]
    positions = [text.index(step) for step in steps]
    assert positions == sorted(positions)
    assert 'languages=["python"]' in text
    assert 'requires-python = ">=3.13"' in text
    assert "from the update branch" in text
    # The script runs before the merge. A closed pull request must not leave the ruleset ahead.
    assert "without a merge" in text
    assert "needs the user" in text


def test_contributing_states_the_limits_of_the_checks(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")
    lines = text.splitlines()
    length_lines = [line for line in lines if "code lines" in line]
    complexity_lines = [line for line in lines if "complexity" in line.lower()]

    if not rendered.languages:
        assert length_lines == []
        assert complexity_lines == []
        return
    args = length_hook(rendered.root)["args"]
    limit = args[args.index("--limit") + 1]
    maximum = tomllib.loads(rendered.text("ruff.toml"))["lint"]["mccabe"]["max-complexity"]
    # Each limit sits alone on a list line, so a joined line fails.
    (length_line,) = length_lines
    (complexity_line,) = complexity_lines
    assert length_line.startswith("- ")
    assert f"at most {limit} code lines" in length_line
    assert "complexity" not in length_line.lower()
    assert complexity_line.startswith("- ")
    assert f"complexity of {maximum} or less" in complexity_line
    assert "code lines" not in complexity_line


def test_the_writing_section_has_the_enforced_rules_for_urls_and_relative_links(
    rendered: Rendered,
) -> None:
    writing = section(rendered.text("CONTRIBUTING.md"), "Writing")
    items = [line for line in writing.splitlines() if line.startswith("- ")]

    (url_rule,) = [line for line in items if "bare URL" in line]
    (link_rule,) = [line for line in items if "relative link" in line]

    # CI runs markdownlint (MD034) and lychee, so each rule says that it is enforced.
    assert "**(enforced)**" in url_rule
    assert "**(enforced)**" in link_rule


def test_the_writing_section_marks_each_rule_that_a_hard_finding_covers(rendered: Rendered) -> None:
    writing = section(rendered.text("CONTRIBUTING.md"), "Writing")
    items = [line for line in writing.splitlines() if line.startswith("- ")]

    enforced = [line for line in items if "**(enforced)**" in line]
    prose = [line for line in items if "**(enforced)**" not in line]

    # The hard rules of the linter are a sentence of more than 25 words, a semicolon and a list item
    # that ends with a conjunction. The other rules of the section stay with the writer.
    assert any("25 words or fewer in a sentence" in line for line in enforced)
    assert any("semicolon" in line for line in enforced)
    assert any("conjunction" in line for line in enforced)
    assert any("20 words or fewer" in line for line in prose)
    assert any("contractions" in line for line in prose)


def test_the_writing_section_points_to_the_prose_check_and_its_exempt_list(
    rendered: Rendered,
) -> None:
    writing = section(rendered.text("CONTRIBUTING.md"), "Writing")

    assert "`make prose`" in writing
    assert "`.prose-lint-exempt`" in writing
    assert "can only shrink" in writing
    assert "`exclude`" in writing  # where Markdown that is not prose goes
    assert "ste-lint.py" not in writing  # nobody has to run the linter by hand


def test_contributing_says_that_the_checks_also_read_untracked_files_in_each_repo(
    rendered: Rendered,
) -> None:
    text = rendered.text("CONTRIBUTING.md")

    (rule,) = [line for line in text.splitlines() if "untracked files" in line]

    # The docs checks run in each repo, so the rule is not only for the length check.
    assert rule.startswith("- `make check`")
    assert ".gitignore" in rule


def test_contributing_names_the_python_test_only_for_python(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")

    assert ("make python-test" in text) == ("python" in rendered.languages)


def test_contributing_has_no_empty_list_item(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")

    assert [line for line in text.splitlines() if re.fullmatch(r"\s*[-*]\s*", line)] == []


def test_contributing_has_the_review_slots(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")

    review = section(text, "Review")
    assert "/msnow:review" in review
    assert review.index("### What can break") < review.index("### Extra majors")


def test_contributing_gives_the_plugin_set_up(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")

    install = "claude plugin install"
    assert f"{install} msnow@msnow-claude --scope project" in text
    assert f"{install} mattpocock-skills@mattpocock --scope project" in text
    # The marketplaces exist only after the trust dialog, so the dialog comes first.
    assert text.index("trust dialog") < text.index(install)


def test_contributing_gives_the_unslop_install_apart_from_the_clone_steps(
    rendered: Rendered,
) -> None:
    intro = rendered.text("CONTRIBUTING.md").split("\n## ", 1)[0]

    paragraphs = intro.split("\n\n")
    (command,) = [i for i, p in enumerate(paragraphs) if "npx skills@1.12.2 add" in p]
    clone_steps = ["claude plugin install", "CLAUDE_CODE_SYNC_PLUGIN_INSTALL"]
    last_step = max(i for i, p in enumerate(paragraphs) if any(s in p for s in clone_steps))
    # The clone steps and their troubleshooting note come first. The skill is per machine.
    assert command > last_step
    around = " ".join(paragraphs[command - 1 : command + 2])
    phrases = ["once on each machine", "Node 22.20 or later", "Confirm the install", "answer no"]
    for phrase in phrases:
        assert phrase in around


def test_the_writing_section_names_the_upstream_skill(rendered: Rendered) -> None:
    text = rendered.text("CONTRIBUTING.md")

    assert "`/unslop`" in section(text, "Writing")
    assert "/msnow:unslop" not in text


def test_claude_md_imports_agents_md(rendered: Rendered) -> None:
    assert rendered.text("CLAUDE.md") == "@AGENTS.md\n"


def test_agents_md_points_to_files_that_exist(rendered: Rendered) -> None:
    text = rendered.text("AGENTS.md")

    paths = [p for p in re.findall(r"`([^`]+)`", text) if p.endswith(".md") or "/" in p]

    assert {"CONTRIBUTING.md", *AGENT_DOCS} <= set(paths)
    assert [p for p in paths if not (rendered.root / p).is_file()] == []


def test_the_triage_doc_names_the_five_labels(rendered: Rendered) -> None:
    text = rendered.text("docs/agents/triage-labels.md")

    labels = ["needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"]
    assert [label for label in labels if f"`{label}`" not in text] == []


def test_the_settings_enable_the_plugins(rendered: Rendered) -> None:
    settings = json.loads(rendered.text(".claude/settings.json"))
    marketplace = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text())
    ours = marketplace["name"]
    plugin = marketplace["plugins"][0]["name"]

    assert settings["model"] == "opusplan"
    assert settings["autoMemoryEnabled"] is False
    assert "env" not in settings
    sources = {name: entry["source"] for name, entry in settings["extraKnownMarketplaces"].items()}
    assert sources[ours] == {"source": "github", "repo": "misnow1/msnow-claude"}
    pinned = sources["mattpocock"]
    assert pinned["source"] == "github"
    assert pinned["repo"] == "mattpocock/skills"
    assert SHA.match(pinned["ref"])
    assert settings["enabledPlugins"] == {
        f"{plugin}@{ours}": True,
        "mattpocock-skills@mattpocock": True,
    }


def test_the_template_has_no_raw_claude_or_agents_md() -> None:
    # Claude Code loads a nested CLAUDE.md of this repo. The .jinja suffix keeps these out.
    raw = [p for p in (REPO_ROOT / "template").rglob("*") if p.name in {"CLAUDE.md", "AGENTS.md"}]

    assert raw == []


def test_contributing_tells_each_clone_to_install_the_hooks(rendered: Rendered) -> None:
    intro = rendered.text("CONTRIBUTING.md").split("\n## ", 1)[0]

    assert "`make hooks`" in intro
    assert "once in each clone" in intro


def test_the_workflow_section_enforces_the_title_and_states_the_commit_rule(
    rendered: Rendered,
) -> None:
    workflow = section(rendered.text("CONTRIBUTING.md"), "Workflow")
    items = [line for line in workflow.splitlines() if line.startswith("- ")]

    (title_rule,) = [line for line in items if "title" in line and "Conventional Commit" in line]
    (commit_rule,) = [line for line in items if "commit message" in line]
    (rename_rule,) = [line for line in items if "auto-merge off and on" in line]

    assert "**(enforced)**" in title_rule
    # CI does not read the commits, so only the hook checks this rule.
    assert "**(enforced)**" not in commit_rule
    assert "Conventional Commit" in commit_rule
    assert "`git commit`" in commit_rule
    assert "rename" in rename_rule


def test_the_writing_section_requires_evidence_and_a_link_for_a_claim(rendered: Rendered) -> None:
    writing = section(rendered.text("CONTRIBUTING.md"), "Writing")

    (rule,) = [line for line in writing.splitlines() if "evidence" in line]

    assert "Support each claim with evidence" in rule
    assert "Link to the source of the claim." in rule
    assert "did not check" in rule
