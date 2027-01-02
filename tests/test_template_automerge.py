"""Run the scripts of the two auto-merge workflows against a stand-in for `gh`."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import FixtureTemplate
from gh_stub import GhStub
from pipeline_support import rendered_repo
from test_template_dependabot import MAJOR, MINOR, PATCH, message

URL = "https://github.com/o/r/pull/5"
SHA = "abc123"
BOT = "dependabot[bot]"
REQUIRED_RULE = [{"type": "required_status_checks"}]


PATCH_COMMIT = {"author": {"login": BOT}, "commit": {"message": message(("a", PATCH))}}


class Workflow:
    """A rendered repo and a stand-in `gh`. Run one `run:` step of a workflow by its name."""

    def __init__(self, tmp_path: Path, released: FixtureTemplate, automerge: str) -> None:
        self.target = rendered_repo(tmp_path, released, ["python"], automerge)
        self.gh = GhStub(tmp_path / "gh-bin")
        self.temp = tmp_path / "runner-temp"
        self.temp.mkdir()
        name = "dependabot-auto-merge.yml" if automerge == "native" else "automerge.yml"
        text = (self.target / ".github" / "workflows" / name).read_text()
        self.jobs: dict[str, Any] = yaml.safe_load(text)["jobs"]
        self.steps: list[dict[str, Any]] = [
            step for job in self.jobs.values() for step in job["steps"]
        ]

    def step(self, name: str) -> dict[str, Any]:
        (found,) = [s for s in self.steps if s.get("name") == name]
        return found

    def run(self, name: str, **env: str) -> subprocess.CompletedProcess[str]:
        base = {
            **os.environ,
            **self.gh.env(),
            "REPO": "o/r",
            "RUNNER_TEMP": str(self.temp),
            "GITHUB_STEP_SUMMARY": str(self.temp / "summary"),
            "GITHUB_OUTPUT": str(self.temp / "output"),
        }
        return subprocess.run(
            ["bash", "-e", "-c", self.step(name)["run"]],
            cwd=self.target,
            env={**base, **env},
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def merges(self) -> list[list[str]]:
        return self.gh.commands("pr", "merge")


# --- Native: enable auto-merge for a patch update, hold the rest ---

HOLD_STEP = "Enable auto-merge for a patch update, or hold the pull request"


def updates(*kinds: str | None) -> str:
    return json.dumps(
        [{"dependencyName": f"d{i}", "updateType": kind} for i, kind in enumerate(kinds)]
    )


@pytest.fixture
def native(tmp_path: Path, released: FixtureTemplate) -> Workflow:
    workflow = Workflow(tmp_path, released, "native")
    workflow.gh.set_state(branch_rules=REQUIRED_RULE)
    return workflow


def decide(workflow: Workflow, payload: str) -> subprocess.CompletedProcess[str]:
    return workflow.run(
        HOLD_STEP,
        GH_TOKEN="t",
        PR_URL=URL,
        HEAD_SHA=SHA,
        BASE="main",
        UPDATES=payload,
    )


def test_a_patch_update_gets_auto_merge_for_its_head_commit(native: Workflow) -> None:
    result = decide(native, updates(PATCH))

    assert result.returncode == 0, result.stderr
    assert native.merges() == [
        ["pr", "merge", "--auto", "--squash", "--match-head-commit", SHA, URL]
    ]


@pytest.mark.parametrize(
    "payload",
    [
        updates(MINOR),
        updates(MAJOR),
        updates(PATCH, MINOR),
        updates(None),
        updates(),
        "[]",
    ],
    ids=["a minor", "a major", "a patch and a minor", "no update type", "no update", "empty list"],
)
def test_any_other_update_is_held_and_auto_merge_is_turned_off(
    native: Workflow, payload: str
) -> None:
    result = decide(native, payload)

    assert result.returncode == 0, result.stderr
    assert native.merges() == [["pr", "merge", "--disable-auto", URL]]
    assert "held" in result.stdout


def test_a_patch_update_is_held_when_no_rule_requires_a_check(native: Workflow) -> None:
    # Without a required check, `gh pr merge --auto` merges at once, before the CI result.
    native.gh.set_state(branch_rules=[{"type": "deletion"}])

    result = decide(native, updates(PATCH))

    assert result.returncode == 0, result.stderr
    assert native.merges() == [["pr", "merge", "--disable-auto", URL]]
    assert "required" in result.stdout


def test_the_rule_is_read_for_the_base_branch_of_the_pull_request(native: Workflow) -> None:
    decide(native, updates(PATCH))

    paths = [c.path for c in native.gh.calls() if c.path.startswith("repos/")]
    assert paths == ["repos/o/r/rules/branches/main"]


def test_the_step_after_a_failure_turns_auto_merge_off(native: Workflow) -> None:
    last = native.jobs["auto-merge"]["steps"][-1]
    assert last["if"] == "failure()"

    result = native.run(last["name"], GH_TOKEN="t", PR_URL=URL)

    assert result.returncode == 0
    assert native.merges() == [["pr", "merge", "--disable-auto", URL]]


# --- Native guard: decide whether a pull request is safe to merge, and hold it if not ---

GUARD = "Decide whether the pull request is safe to merge"
WORKFLOW_FILE = ".github/workflows/dependabot-auto-merge.yml"
RULE_FILE = "scripts/dependabot-patch-only"


def file(name: str, previous: str | None = None) -> dict[str, str]:
    return {"filename": name, "previous_filename": previous} if previous else {"filename": name}


def guard(
    workflow: Workflow,
    *files: dict[str, str],
    commits: list[dict[str, Any]] | None = None,
    head: str = "abc",
    author: str = BOT,
) -> subprocess.CompletedProcess[str]:
    workflow.gh.set_state(
        pr_files={"5": list(files)},
        commits={"5": commits if commits is not None else [PATCH_COMMIT]},
        pulls={"5": {"head": {"sha": head}}},
    )
    return workflow.run(GUARD, GH_TOKEN="t", NUMBER="5", PR_URL=URL, HEAD_SHA="abc", AUTHOR=author)


def verdict(workflow: Workflow) -> str:
    return (workflow.temp / "output").read_text().strip()


def test_a_pull_request_that_changes_other_files_is_safe(native: Workflow) -> None:
    result = guard(native, file(".github/workflows/shared.yml"), file("uv.lock"))

    assert result.returncode == 0, result.stderr
    assert verdict(native) == "safe=true"
    assert native.merges() == []


@pytest.mark.parametrize(
    "files",
    [
        [file(WORKFLOW_FILE)],
        [file("uv.lock"), file(RULE_FILE)],
        [file("renamed.yml", WORKFLOW_FILE)],
        [file(RULE_FILE.replace("-only", "-none"), RULE_FILE)],
        [],
    ],
    ids=[
        "the workflow",
        "the rule script",
        "a rename of the workflow",
        "a rename of the rule",
        "no file",
    ],
)
def test_a_pull_request_that_changes_the_workflow_or_the_rule_is_held_and_auto_merge_is_off(
    native: Workflow, files: list[dict[str, str]]
) -> None:
    result = guard(native, *files)

    assert result.returncode == 0, result.stderr
    assert verdict(native) == "safe=false"
    assert native.merges() == [["pr", "merge", "--disable-auto", URL]]
    assert "held" in result.stdout


@pytest.mark.parametrize(
    ("commits", "head"),
    [
        ([PATCH_COMMIT, {"author": {"login": "someone"}, "commit": {"message": "fix: x"}}], "abc"),
        ([{"author": None, "commit": {"message": "fix: x"}}], "abc"),
        ([], "abc"),
        ([PATCH_COMMIT], "newer"),
    ],
    ids=["a commit of a person", "a commit with no author", "no commit", "a head that moved"],
)
def test_a_pull_request_with_a_foreign_commit_or_a_moved_head_is_held(
    native: Workflow, commits: list[dict[str, Any]], head: str
) -> None:
    result = guard(native, file("uv.lock"), commits=commits, head=head)

    assert result.returncode == 0, result.stderr
    assert verdict(native) == "safe=false"
    assert native.merges() == [["pr", "merge", "--disable-auto", URL]]
    assert "held" in result.stdout


def test_a_failed_file_list_fails_the_guard_and_writes_no_verdict(native: Workflow) -> None:
    native.gh.set_state(commits={"5": [PATCH_COMMIT]}, pulls={"5": {"head": {"sha": "abc"}}})
    native.gh.fail("GET", "repos/o/r/pulls/5/files", 500, "boom")

    result = native.run(GUARD, GH_TOKEN="t", NUMBER="5", PR_URL=URL, HEAD_SHA="abc", AUTHOR=BOT)

    assert result.returncode != 0
    assert not (native.temp / "output").exists()
    assert "repos/o/r/pulls/5/files" in [call.path for call in native.gh.calls()]


def test_the_guard_passes_a_pull_request_of_a_person_with_no_call(native: Workflow) -> None:
    # The token of a pull request from a fork cannot write, so the guard must not try.
    result = guard(native, file(WORKFLOW_FILE), author="someone")

    assert result.returncode == 0, result.stderr
    assert verdict(native) == "safe=false"
    assert native.gh.calls() == []
    assert native.merges() == []


def test_the_guard_fails_when_it_cannot_turn_auto_merge_off_on_a_hold(native: Workflow) -> None:
    native.gh.set_state(pr_fail=[URL])

    result = guard(native, file(WORKFLOW_FILE))

    assert result.returncode != 0
    assert native.merges() == [["pr", "merge", "--disable-auto", URL]]
    assert not (native.temp / "output").exists()


def test_the_guard_step_after_a_failure_turns_auto_merge_off(native: Workflow) -> None:
    last = native.jobs["guard"]["steps"][-1]
    assert last["if"] == "failure()"

    result = native.run(last["name"], GH_TOKEN="t", PR_URL=URL)

    assert result.returncode == 0
    assert native.merges() == [["pr", "merge", "--disable-auto", URL]]


# --- Sweep: merge a green Dependabot pull request that holds only patch updates ---

CLASSIFY = "Classify open pull requests"
MERGE = "Merge each pull request that is ready"
GREEN = [
    {
        "name": "file-length",
        "status": "COMPLETED",
        "conclusion": "SUCCESS",
        "workflowName": "Shared checks",
    }
]


def pull(number: int = 7, **fields: Any) -> dict[str, Any]:
    pr = {
        "number": number,
        "author": {"login": "app/dependabot"},
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "headRefOid": f"sha{number}",
        "statusCheckRollup": GREEN,
    }
    return {**pr, **fields}


class Sweep(Workflow):
    def sweep(
        self,
        *prs: dict[str, Any],
        commits: dict[int, list[dict[str, Any]]] | None = None,
        token: str = "t",
        rule: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        rule = rule or (self.target / "scripts" / "dependabot-patch-only").read_text()
        self.gh.set_state(
            pr_list=list(prs),
            commits={str(n): c for n, c in (commits or {}).items()},
            files={"scripts/dependabot-patch-only": rule},
        )
        first = self.run(CLASSIFY, GH_TOKEN="t")
        assert first.returncode == 0, first.stderr
        return self.run(MERGE, GH_TOKEN=token)

    def merged(self) -> list[str]:
        return [argv[2] for argv in self.merges()]


@pytest.fixture
def swept(tmp_path: Path, released: FixtureTemplate) -> Sweep:
    sweep = Sweep(tmp_path, released, "sweep")
    sweep.gh.set_state(default_branch="trunk")
    return sweep


def test_a_green_dependabot_pull_request_of_patch_updates_is_merged_at_its_head(
    swept: Sweep,
) -> None:
    result = swept.sweep(pull(7), commits={7: [PATCH_COMMIT]})

    assert result.returncode == 0, result.stderr
    assert swept.merges() == [
        [
            "pr",
            "merge",
            "7",
            "--repo",
            "o/r",
            "--squash",
            "--delete-branch",
            "--match-head-commit",
            "sha7",
        ]
    ]


@pytest.mark.parametrize("login", ["app/dependabot", "dependabot[bot]", "dependabot"])
def test_each_form_of_the_dependabot_login_counts(swept: Sweep, login: str) -> None:
    swept.sweep(pull(7, author={"login": login}), commits={7: [PATCH_COMMIT]})

    assert swept.merged() == ["7"]


def test_a_pull_request_of_a_person_is_left_alone(swept: Sweep) -> None:
    swept.sweep(pull(7, author={"login": "someone"}), commits={7: [PATCH_COMMIT]})

    assert swept.merges() == []


@pytest.mark.parametrize(
    "fields",
    [
        {"isDraft": True},
        {"mergeable": "CONFLICTING"},
        {"mergeable": "UNKNOWN"},
        {"statusCheckRollup": []},
        {
            "statusCheckRollup": [
                {"name": "x", "status": "IN_PROGRESS", "conclusion": "", "workflowName": "w"}
            ]
        },
        {
            "statusCheckRollup": [
                *GREEN,
                {"name": "y", "status": "COMPLETED", "conclusion": "FAILURE", "workflowName": "w"},
            ]
        },
    ],
    ids=[
        "a draft",
        "a conflict",
        "unknown merge state",
        "no checks",
        "a pending check",
        "a failed check",
    ],
)
def test_a_pull_request_that_is_not_green_is_left_alone(
    swept: Sweep, fields: dict[str, Any]
) -> None:
    swept.sweep(pull(7, **fields), commits={7: [PATCH_COMMIT]})

    assert swept.merges() == []


def test_a_failed_check_that_is_named_sweep_in_another_workflow_still_blocks(swept: Sweep) -> None:
    other = {"name": "sweep", "status": "COMPLETED", "conclusion": "FAILURE", "workflowName": "x"}

    swept.sweep(pull(7, statusCheckRollup=[*GREEN, other]), commits={7: [PATCH_COMMIT]})

    assert swept.merges() == []


def test_the_rule_script_is_read_from_the_default_branch(swept: Sweep) -> None:
    swept.sweep(pull(7), commits={7: [PATCH_COMMIT]})

    assert "repos/o/r/contents/scripts/dependabot-patch-only?ref=trunk" in [
        call.path for call in swept.gh.calls()
    ]


def test_the_copy_from_the_default_branch_is_the_rule_that_runs(swept: Sweep) -> None:
    always_holds = "#!/bin/sh\ncat >/dev/null\nexit 1\n"

    swept.sweep(pull(7), commits={7: [PATCH_COMMIT]}, rule=always_holds)

    assert swept.merges() == []


def test_a_check_of_the_sweep_with_no_workflow_name_does_not_block_a_merge(swept: Sweep) -> None:
    own = {"name": "sweep", "status": "IN_PROGRESS", "conclusion": ""}

    swept.sweep(pull(7, statusCheckRollup=[*GREEN, own]), commits={7: [PATCH_COMMIT]})

    assert swept.merged() == ["7"]


def test_the_check_of_the_sweep_itself_does_not_block_a_merge(swept: Sweep) -> None:
    own = {"name": "sweep", "status": "IN_PROGRESS", "conclusion": "", "workflowName": "automerge"}

    swept.sweep(pull(7, statusCheckRollup=[*GREEN, own]), commits={7: [PATCH_COMMIT]})

    assert swept.merged() == ["7"]


@pytest.mark.parametrize(
    "commits",
    [
        [{"author": {"login": BOT}, "commit": {"message": message(("a", MINOR))}}],
        [{"author": {"login": BOT}, "commit": {"message": message(("a", None))}}],
        [PATCH_COMMIT, {"author": {"login": "someone"}, "commit": {"message": "fix: x"}}],
        [{"author": {"login": "someone"}, "commit": {"message": message(("a", PATCH))}}],
        [{"author": None, "commit": {"message": message(("a", PATCH))}}],
        [PATCH_COMMIT, {"author": {"login": BOT}, "commit": {"message": "fix: x"}}],
        [],
    ],
    ids=[
        "a minor",
        "no update type",
        "a commit of a person",
        "a patch message from a person",
        "a commit with no author",
        "a message of Dependabot with no update",
        "no commit",
    ],
)
def test_a_pull_request_that_holds_more_than_patch_updates_is_left_alone(
    swept: Sweep, commits: list[dict[str, Any]]
) -> None:
    swept.sweep(pull(7), commits={7: commits})

    assert swept.merges() == []


def test_a_missing_secret_fails_the_merge_step_when_a_pull_request_is_ready(swept: Sweep) -> None:
    result = swept.sweep(pull(7), commits={7: [PATCH_COMMIT]}, token="")

    assert result.returncode != 0
    assert "PR_UPDATE_TOKEN" in result.stdout + result.stderr
    assert swept.merges() == []


def test_a_missing_secret_is_no_error_when_nothing_is_ready(swept: Sweep) -> None:
    result = swept.sweep(pull(7, isDraft=True), commits={7: [PATCH_COMMIT]}, token="")

    assert result.returncode == 0, result.stderr


def test_a_failed_merge_does_not_stop_the_next_one(swept: Sweep) -> None:
    swept.gh.set_state(pr_fail=["7"])

    result = swept.sweep(pull(7), pull(8), commits={7: [PATCH_COMMIT], 8: [PATCH_COMMIT]})

    assert result.returncode == 0, result.stderr
    assert swept.merged() == ["7", "8"]
    assert "7" in result.stdout + result.stderr


def test_the_base_branch_comes_from_the_default_branch_of_the_repo(swept: Sweep) -> None:
    swept.sweep(pull(7), commits={7: [PATCH_COMMIT]})

    assert swept.gh.commands("repo", "view")
    (listing,) = swept.gh.commands("pr", "list")
    assert listing[listing.index("--base") + 1] == "trunk"
