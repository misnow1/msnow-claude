"""The Dependabot config, the patch-only rule and the two auto-merge workflows of the template."""

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_ROOT, FixtureTemplate
from pipeline_support import (
    LANGUAGE_SETS,
    PINNED,
    rendered_repo,
    required_checks,
    triggers_of,
)

RULE = REPO_ROOT / "template" / "scripts" / "dependabot-patch-only"
PATCH = "version-update:semver-patch"
MINOR = "version-update:semver-minor"
MAJOR = "version-update:semver-major"
NATIVE = ".github/workflows/dependabot-auto-merge.yml"
SWEEP = ".github/workflows/automerge.yml"


def rule(mode: str, text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(RULE), mode],
        input=text,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def message(*updates: tuple[str, str | None], header: str = "chore(deps): bump a") -> str:
    """A commit message like the ones of Dependabot. An update with no type has no update-type."""
    lines = [header, "", "---", "updated-dependencies:"]
    for name, kind in updates:
        lines += [f"- dependency-name: {name}", "  dependency-version: 1.2.3"]
        lines += ["  dependency-type: direct:production"]
        if kind:
            lines.append(f"  update-type: {kind}")
    return "\n".join([*lines, "...", ""])


def records(*messages: str) -> str:
    """The input of the commits mode: each message ends with the separator character."""
    return "".join(f"{text}\x1e" for text in messages) + "\n"


@pytest.mark.parametrize(
    ("text", "code"),
    [
        (f"{PATCH}\n", 0),
        (f"{PATCH}\n{PATCH}\n", 0),
        (f"{PATCH}\n{PATCH}", 0),
        (f"{MINOR}\n", 1),
        (f"{MAJOR}\n", 1),
        ("", 1),
        ("\n", 1),
        ("none\n", 1),
        (f"{PATCH}\n\n{PATCH}\n", 1),
        (f"{PATCH}\n{MINOR}", 1),
        (f"{MINOR}\n{PATCH}\n", 1),
        (f"{PATCH}x\n", 1),
        (f"{PATCH} \n", 1),
    ],
    ids=[
        "one patch",
        "two patches",
        "no final newline",
        "a minor",
        "a major",
        "no input",
        "a blank line",
        "no type",
        "a blank line between",
        "patch then minor with no final newline",
        "minor then patch",
        "a longer word",
        "a trailing space",
    ],
)
def test_types_mode_merges_only_when_each_update_is_a_patch(text: str, code: int) -> None:
    assert rule("types", text).returncode == code


@pytest.mark.parametrize(
    ("text", "code"),
    [
        (records(message(("a", PATCH))), 0),
        (records(message(("a", PATCH), ("b", PATCH))), 0),
        (records(message(("a", PATCH)), message(("b", PATCH))), 0),
        (records(message(("a", PATCH), ("b", MINOR))), 1),
        (records(message(("a", PATCH), ("b", None))), 1),
        (records(message(("a", None))), 1),
        (records("fix: a change that a person wrote"), 1),
        (records(message(("a", PATCH)), "fix: a change that a person wrote"), 1),
        (records("fix: a change that a person wrote", message(("a", PATCH))), 1),
        (records(message(("a", PATCH)), ""), 1),
        ("", 1),
        ("\n", 1),
    ],
    ids=[
        "one patch",
        "a group of patches",
        "two commits of patches",
        "a minor in a group",
        "an entry with no type in a group",
        "an entry with no type",
        "a message of a person",
        "a message of a person after a patch",
        "a message of a person before a patch",
        "an empty message after a patch",
        "no input",
        "a blank line",
    ],
)
def test_commits_mode_holds_a_message_that_dependabot_did_not_write(text: str, code: int) -> None:
    assert rule("commits", text).returncode == code


@pytest.mark.parametrize("args", [[], ["other"], ["types", "extra"]])
def test_a_bad_mode_is_a_usage_error(args: list[str]) -> None:
    result = subprocess.run(
        ["sh", str(RULE), *args],
        input="",
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )

    assert result.returncode == 2
    assert "usage" in result.stderr


def test_the_rule_names_what_it_held() -> None:
    result = rule("types", f"{PATCH}\n{MINOR}\n")

    assert result.returncode == 1
    assert MINOR in result.stdout


def written(target: Path, name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((target / name).read_text())
    return loaded


ECOSYSTEMS = {
    "none": ["github-actions", "pre-commit"],
    "python": ["docker", "github-actions", "pre-commit", "uv"],
}


@pytest.mark.parametrize("name", list(LANGUAGE_SETS))
def test_dependabot_has_an_entry_for_each_ecosystem_of_the_languages(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])

    config = written(target, ".github/dependabot.yml")

    assert config["version"] == 2
    assert sorted(entry["package-ecosystem"] for entry in config["updates"]) == ECOSYSTEMS[name]


@pytest.mark.parametrize("name", list(LANGUAGE_SETS))
def test_each_entry_has_separate_patch_and_minor_groups_and_a_chore_prefix(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name])

    for entry in written(target, ".github/dependabot.yml")["updates"]:
        eco = entry["package-ecosystem"]
        assert entry["commit-message"] == {"prefix": "chore", "include": "scope"}, eco
        assert entry["schedule"]["interval"] == "weekly", eco
        assert entry["directory"] == "/", eco
        groups = entry["groups"]
        assert set(groups) == {f"{eco}-patch", f"{eco}-minor"}, eco
        assert groups[f"{eco}-patch"] == {"patterns": ["*"], "update-types": ["patch"]}, eco
        assert groups[f"{eco}-minor"] == {"patterns": ["*"], "update-types": ["minor"]}, eco


def test_the_docker_entry_leaves_the_uv_version_to_copier_update(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])

    docker = next(
        e
        for e in written(target, ".github/dependabot.yml")["updates"]
        if e["package-ecosystem"] == "docker"
    )

    assert docker["ignore"] == [
        {"dependency-name": "*astral-sh/uv", "update-types": [MAJOR, MINOR, PATCH]}
    ]
    assert (target / "Dockerfile.test").is_file()


@pytest.mark.parametrize(
    ("automerge", "written_name", "absent"),
    [("native", NATIVE, SWEEP), ("sweep", SWEEP, NATIVE)],
)
def test_each_answer_writes_its_own_workflow_and_never_the_update_workflow(
    tmp_path: Path, released: FixtureTemplate, automerge: str, written_name: str, absent: str
) -> None:
    target = rendered_repo(tmp_path, released, ["python"], automerge)

    assert (target / written_name).is_file()
    assert not (target / absent).exists()
    assert not (target / ".github/workflows/update-open-prs.yml").exists()
    assert (target / "scripts/dependabot-patch-only").is_file()


def run_steps(workflow: dict[str, Any]) -> list[str]:
    return [
        step["run"] for job in workflow["jobs"].values() for step in job["steps"] if "run" in step
    ]


def native(tmp_path: Path, released: FixtureTemplate) -> dict[str, Any]:
    return written(rendered_repo(tmp_path, released, [], "native"), NATIVE)


def test_the_native_workflow_has_the_pull_request_trigger_and_read_permissions(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    workflow = native(tmp_path, released)

    # GitHub blocks pull_request_target on public repos by default, so the workflow must not use it.
    assert list(triggers_of(workflow)) == ["pull_request"]
    assert workflow["permissions"] == {"contents": "read"}
    assert sorted(workflow["jobs"]) == ["auto-merge", "guard"]


def test_each_native_job_has_a_timeout_and_the_permissions_that_it_needs(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    jobs = native(tmp_path, released)["jobs"]

    for job in jobs.values():
        assert job["timeout-minutes"] == 5
        assert job["permissions"] == {"contents": "write", "pull-requests": "write"}
    # The ruleset requires the guard. GitHub counts a skipped job as a success, so it has no `if`.
    assert "if" not in jobs["guard"]
    # The author of the pull request, not `github.actor`. A person who pushes to a Dependabot pull
    # request must not skip the hold.
    env = jobs["guard"]["steps"][0]["env"]
    assert env["AUTHOR"] == "${{ github.event.pull_request.user.login }}"
    assert "github.event.pull_request.number" in jobs["auto-merge"]["concurrency"]["group"]


def test_the_guard_uses_no_action_and_the_write_job_waits_for_it(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    jobs = native(tmp_path, released)["jobs"]

    # A new version of an action must never run with the write token before a person reviews it.
    assert [step for step in jobs["guard"]["steps"] if "uses" in step] == []
    assert jobs["auto-merge"]["needs"] == "guard"
    assert jobs["auto-merge"]["if"] == "needs.guard.outputs.safe == 'true'"
    assert jobs["guard"]["outputs"] == {"safe": "${{ steps.files.outputs.safe }}"}


def test_the_native_actions_are_pinned_and_checkout_has_no_stored_credentials(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    steps = native(tmp_path, released)["jobs"]["auto-merge"]["steps"]

    metadata = next(s for s in steps if "fetch-metadata" in s.get("uses", ""))
    checkout = next(s for s in steps if "checkout" in s.get("uses", ""))
    assert PINNED.match(metadata["uses"])
    assert PINNED.match(checkout["uses"])
    assert metadata["uses"].startswith("dependabot/fetch-metadata@")
    assert checkout["with"]["persist-credentials"] is False


@pytest.mark.parametrize("automerge", ["native", "sweep"])
def test_no_run_step_has_an_expression_in_its_script(
    tmp_path: Path, released: FixtureTemplate, automerge: str
) -> None:
    target = rendered_repo(tmp_path, released, ["python"], automerge)
    workflow = written(target, NATIVE if automerge == "native" else SWEEP)

    # A value comes in through env. An expression in the script could run as code.
    assert run_steps(workflow)
    assert [text for text in run_steps(workflow) if "${{" in text] == []


def sweep(tmp_path: Path, released: FixtureTemplate, languages: list[str]) -> dict[str, Any]:
    return written(rendered_repo(tmp_path, released, languages, "sweep"), SWEEP)


def test_the_sweep_has_no_label_path_and_no_pull_request_trigger(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"], "sweep")
    text = (target / SWEEP).read_text()

    workflow = yaml.safe_load(text)

    assert sorted(triggers_of(workflow)) == ["schedule", "workflow_dispatch", "workflow_run"]
    assert "label" not in text.lower()
    assert "pull_request" not in text
    assert "dependabot[bot]" in text


def test_the_sweep_has_read_permissions_a_timeout_and_the_names_that_its_filter_expects(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    workflow = sweep(tmp_path, released, ["python"])

    assert workflow["name"] == "automerge"
    assert workflow["concurrency"] == {"group": "automerge", "cancel-in-progress": False}
    assert set(workflow["permissions"].values()) == {"read"}
    assert set(workflow["permissions"]) == {
        "contents",
        "pull-requests",
        "checks",
        "statuses",
        "actions",
    }
    ((job_id, job),) = workflow["jobs"].items()
    assert job_id == "sweep"
    assert job["timeout-minutes"] == 15


def test_the_sweep_merges_with_the_secret_and_reads_with_the_default_token(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    workflow = sweep(tmp_path, released, ["python"])

    steps = {step["name"]: step for step in workflow["jobs"]["sweep"]["steps"] if "name" in step}
    assert steps["Classify open pull requests"]["env"]["GH_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"
    assert steps["Merge each pull request that is ready"]["env"]["GH_TOKEN"] == (
        "${{ secrets.PR_UPDATE_TOKEN }}"
    )


def test_the_sweep_has_no_action_so_that_no_unreviewed_version_runs_before_the_token(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    workflow = sweep(tmp_path, released, ["python"])

    # A Dependabot bump of an action here would merge with no review, then run with the secret.
    assert [s for s in workflow["jobs"]["sweep"]["steps"] if "uses" in s] == []


@pytest.mark.parametrize("name", list(LANGUAGE_SETS))
def test_the_sweep_runs_after_each_workflow_that_holds_a_required_check(
    tmp_path: Path, released: FixtureTemplate, name: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name], "sweep")
    required = set(required_checks(target))
    needed = set()
    for path in sorted((target / ".github" / "workflows").glob("*.y*ml")):
        workflow = yaml.safe_load(path.read_text())
        jobs = {job.get("name", job_id) for job_id, job in workflow["jobs"].items()}
        if jobs & required:
            needed.add(workflow["name"])

    listed = set(triggers_of(written(target, SWEEP))["workflow_run"]["workflows"])

    assert needed
    assert needed <= listed


@pytest.mark.parametrize(("automerge", "present"), [("sweep", True), ("native", False)])
def test_contributing_gives_the_token_step_only_for_the_sweep(
    tmp_path: Path, released: FixtureTemplate, automerge: str, present: bool
) -> None:
    target = rendered_repo(tmp_path, released, [], automerge)
    text = (target / "CONTRIBUTING.md").read_text()

    assert ("PR_UPDATE_TOKEN" in text) == present
    if present:
        for phrase in [
            "fine-grained",
            "this repo",
            "contents",
            "pull requests",
            "expiry",
        ]:
            assert re.search(phrase, text), phrase
