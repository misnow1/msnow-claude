"""The plugin files: the reviewer agents keep their model and have no write tool."""

import json
from typing import Any

import pytest
import yaml
from conftest import REPO_ROOT

PLUGIN = REPO_ROOT / "plugins" / "msnow"
AGENTS = PLUGIN / "agents"
CODE_REVIEWERS = ["standards-reviewer", "spec-reviewer", "correctness-reviewer"]
# The tool lists are literals from ticket #35, not read from the agent files.
CODE_REVIEWER_TOOLS = ["Read", "Grep", "Glob", "Bash"]
ISSUE_REVIEWER_TOOLS = ["Read", "Grep", "Glob", "Bash", "WebFetch", "WebSearch"]
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def read_agent(name: str) -> tuple[dict[str, Any], str]:
    """Return the frontmatter and the body of an agent file."""
    text = (AGENTS / f"{name}.md").read_text()
    # Claude Code ignores the frontmatter of a file that does not start with it. The agent then
    # runs on the session model with every tool, and `claude plugin validate` only warns.
    assert text.startswith("---\n"), "the frontmatter must start on the first line"
    _, front, body = text.split("---\n", 2)
    meta = yaml.safe_load(front)
    assert isinstance(meta, dict)
    return meta, body


def tools_of(meta: dict[str, Any]) -> list[str]:
    # A missing `tools` field gives the agent every tool, so a missing field is a failure.
    assert "tools" in meta, "no tools field: the agent would inherit every tool"
    return [tool.strip() for tool in meta["tools"].split(",")]


def test_the_plugin_holds_exactly_these_agents() -> None:
    names = sorted(path.stem for path in AGENTS.glob("*.md"))
    assert names == sorted([*CODE_REVIEWERS, "issue-reviewer"])


@pytest.mark.parametrize("name", [*CODE_REVIEWERS, "issue-reviewer"])
def test_an_agent_runs_on_opus_and_has_no_write_tool(name: str) -> None:
    meta, _ = read_agent(name)
    assert meta["name"] == name
    assert meta["model"] == "opus"
    assert WRITE_TOOLS.isdisjoint(tools_of(meta))


@pytest.mark.parametrize("name", CODE_REVIEWERS)
def test_a_code_reviewer_has_exactly_the_read_tools(name: str) -> None:
    meta, _ = read_agent(name)
    assert tools_of(meta) == CODE_REVIEWER_TOOLS


def test_the_issue_reviewer_has_exactly_its_read_tools() -> None:
    meta, _ = read_agent("issue-reviewer")
    assert tools_of(meta) == ISSUE_REVIEWER_TOOLS


@pytest.mark.parametrize("name", [*CODE_REVIEWERS, "issue-reviewer"])
def test_an_agent_prompt_limits_bash_to_reading(name: str) -> None:
    _, body = read_agent(name)
    assert "Use Bash only to read" in body


def test_the_marketplace_lists_the_msnow_plugin() -> None:
    marketplace = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text())
    assert marketplace["name"] == "msnow-claude"
    # `claude plugin validate` rejects a string here, and CI does not run that command.
    assert isinstance(marketplace["owner"], dict)
    assert marketplace["owner"]["name"]
    assert [(p["name"], p["source"]) for p in marketplace["plugins"]] == [
        ("msnow", "./plugins/msnow")
    ]


def test_the_plugin_manifest_is_named_msnow() -> None:
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == "msnow"


def test_the_review_skill_starts_the_three_agents_and_keeps_their_model() -> None:
    skill = (PLUGIN / "skills" / "review" / "SKILL.md").read_text()
    assert skill.startswith("---\nname: review\n")
    assert "git diff --merge-base main" in skill
    for name in CODE_REVIEWERS:
        assert f"msnow:{name}" in skill
    # A `model` parameter on the Agent call beats the `model: opus` of the agent file.
    assert "Do not pass `model`" in skill


def test_the_plugin_holds_no_unslop() -> None:
    # `unslop` comes from its upstream repo, so the plugin ships no copy of it.
    skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
    assert [p for p in skills if p.parent.name == "unslop"] == []
    assert [p for p in skills if "name: unslop\n" in p.read_text()] == []
    assert list(PLUGIN.rglob("ste-lint.py")) == []


def read_skill(name: str) -> str:
    text = (PLUGIN / "skills" / name / "SKILL.md").read_text()
    assert text.startswith(f"---\nname: {name}\n")
    return text


def test_the_bootstrap_skill_runs_copier_without_a_ref() -> None:
    skill = read_skill("bootstrap")

    assert "uvx copier copy --defaults --overwrite" in skill
    assert "gh:misnow1/msnow-claude" in skill
    assert "uvx copier update --defaults" in skill
    # The default ref is the newest tag. A ref in the skill would pin an old or unreleased layout.
    assert "--vcs-ref" not in skill


def test_the_bootstrap_skill_guards_the_user_files_and_the_project() -> None:
    skill = read_skill("bootstrap")

    # Copier overwrites and deletes files in place, so it never runs in the user's folder.
    assert "fresh clone" in skill
    assert "git check-ignore --no-index" in skill
    assert "`uv.lock`" in skill
    assert "`[tool.ruff]`" in skill
    assert "`[tool.mypy]`" in skill
    assert "`PR_UPDATE_TOKEN`" in skill
    assert "/msnow:review" in skill


def test_the_bootstrap_skill_runs_the_settings_script_after_the_merge() -> None:
    skill = read_skill("bootstrap")

    assert skill.index("After the merge") < skill.index("scripts/github-settings --dry-run")


def test_the_bootstrap_skill_checks_the_default_branch_and_the_applied_version() -> None:
    skill = read_skill("bootstrap")

    # The clone holds the default branch, so the checks read it and not the working folder.
    assert "git ls-tree origin/BRANCH uv.lock" in skill
    # Before the tag v0.2.0, a plain copy takes v0.1.0, which writes almost nothing.
    assert "`v0.2.0` or later" in skill
    # A project config file of the same tool overrides or hides the template file.
    for name in ["`.ruff.toml`", "`.mypy.ini`", "`setup.cfg`"]:
        assert name in skill


def test_the_bootstrap_skill_runs_the_checks_script_of_an_update_before_the_merge() -> None:
    skill = read_skill("bootstrap")

    assert skill.index("`REQUIRED_CHECKS`") < skill.index("## 10. After the merge")
    # The reviewers start in the session folder, so they need the path of the clone.
    assert "absolute path of the fresh clone" in skill
