"""The GitHub settings script of the template, run against a stand-in for `gh`."""

import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import FixtureTemplate
from gh_stub import Call, GhStub
from pipeline_support import BASE_CHECKS, expected_checks, rendered_repo

R = "repos/o/r"
PLAN_LIMIT = "Upgrade to GitHub Pro or make this repository public to enable this feature."
RULESETS = f"{R}/rulesets?includes_parents=false"
LABELS = ["needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"]
SECURITY_CALLS = {
    "vulnerability-alerts": ("PUT", f"{R}/vulnerability-alerts", None),
    "automated-security-fixes": ("PUT", f"{R}/automated-security-fixes", None),
    "secret-scanning": (
        "PATCH",
        R,
        {"security_and_analysis": {"secret_scanning": {"status": "enabled"}}},
    ),
    "push-protection": (
        "PATCH",
        R,
        {"security_and_analysis": {"secret_scanning_push_protection": {"status": "enabled"}}},
    ),
}


class Settings:
    """A repo with the template rendered, and a `gh` stand-in to run its script against."""

    def __init__(self, tmp_path: Path, released: FixtureTemplate, **options: Any) -> None:
        self.target = rendered_repo(tmp_path, released, **options)
        self.gh = GhStub(tmp_path / "gh-bin")

    def run(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        inherited = {k: v for k, v in os.environ.items() if k != "GH_REPO"}
        full = {**inherited, **self.gh.env(), **(env or {})}
        return subprocess.run(
            ["sh", "scripts/github-settings", *args],
            cwd=self.target,
            env=full,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def apply(self) -> subprocess.CompletedProcess[str]:
        return self.run("--repo", "o/r")


SettingsFactory = Callable[..., Settings]


@pytest.fixture
def settings(tmp_path: Path, released: FixtureTemplate) -> SettingsFactory:
    def make(languages: list[str] | None = None, automerge: str = "native") -> Settings:
        return Settings(tmp_path, released, languages=languages or [], automerge=automerge)

    return make


def bodies(calls: list[Call], method: str, path: str) -> list[Any]:
    return [call.body for call in calls if (call.method, call.path) == (method, path)]


def ruleset_body(calls: list[Call]) -> dict[str, Any]:
    (body,) = [
        call.body for call in calls if call.method in ("POST", "PUT") and "rulesets" in call.path
    ]
    assert isinstance(body, dict)
    return body


def test_a_dry_run_prints_the_calls_and_runs_no_gh_command(settings: SettingsFactory) -> None:
    run = settings()

    result = run.run("--dry-run", "--repo", "o/r")

    assert result.returncode == 0, result.stderr
    assert "repo: o/r" in result.stdout
    assert f"PATCH {R}" in result.stdout
    assert f"GET {RULESETS} (read, not run)" in result.stdout
    assert run.gh.calls() == []


@pytest.mark.parametrize("args", [[], ["--dry-run"]], ids=["a run", "a dry run"])
def test_no_repo_is_a_usage_error_and_runs_no_gh_command(
    settings: SettingsFactory, args: list[str]
) -> None:
    run = settings()

    result = run.run(*args)

    assert result.returncode == 2
    assert "--repo" in result.stderr
    assert run.gh.calls() == []


@pytest.mark.parametrize(
    "repo",
    ["o", "a/b/c", "o/r;x", "", "o/..", "../..", ".a/b"],
    ids=["one part", "three", "shell", "empty", "dots", "two dots", "leading dot"],
)
def test_a_repo_that_is_not_owner_and_name_is_a_usage_error(
    settings: SettingsFactory, repo: str
) -> None:
    run = settings()

    result = run.run("--repo", repo)

    assert result.returncode == 2
    assert run.gh.calls() == []


def test_gh_repo_sets_the_target_and_each_path_names_it(settings: SettingsFactory) -> None:
    run = settings()

    result = run.run(env={"GH_REPO": "a/b"})

    assert result.returncode == 0, result.stderr
    assert run.gh.calls()
    assert {call.path.split("/")[1:3] == ["a", "b"] for call in run.gh.calls()} == {True}


def test_the_repo_option_beats_gh_repo(settings: SettingsFactory) -> None:
    run = settings()

    result = run.run("--repo", "o/r", env={"GH_REPO": "a/b"})

    assert result.returncode == 0, result.stderr
    assert {call.path.split("/")[1:3] == ["o", "r"] for call in run.gh.calls()} == {True}


def test_squash_is_the_only_merge_method_and_the_branch_is_deleted_after_a_merge(
    settings: SettingsFactory,
) -> None:
    run = settings()

    run.apply()

    first = bodies(run.gh.calls(), "PATCH", R)[0]
    assert first == {
        "allow_squash_merge": True,
        "allow_merge_commit": False,
        "allow_rebase_merge": False,
        "squash_merge_commit_title": "PR_TITLE",
        "squash_merge_commit_message": "PR_BODY",
        "delete_branch_on_merge": True,
    }
    assert {"allow_auto_merge": True} in bodies(run.gh.calls(), "PATCH", R)


def test_a_new_repo_gets_each_triage_label_and_the_names_match_the_triage_doc(
    settings: SettingsFactory,
) -> None:
    run = settings()

    run.apply()

    posted = bodies(run.gh.calls(), "POST", f"{R}/labels")
    assert [body["name"] for body in posted] == LABELS
    assert all(body["color"] and body["description"] for body in posted)
    doc = (run.target / "docs" / "agents" / "triage-labels.md").read_text()
    rows = re.findall(r"^\| `[^`]+`\s*\| `([^`]+)`\s*\| ([^|]+?)\s*\|", doc, re.MULTILINE)
    assert [name for name, _ in rows] == LABELS
    # The script says the same as the doc about each label.
    assert [(body["name"], body["description"]) for body in posted] == [
        (name, meaning) for name, meaning in rows
    ]


def test_an_existing_label_is_updated_and_not_created_again(settings: SettingsFactory) -> None:
    run = settings()
    run.gh.set_state(labels={name: {"name": name} for name in LABELS})

    result = run.apply()

    assert result.returncode == 0, result.stderr
    calls = run.gh.calls()
    assert [c.path for c in calls if c.method == "PATCH" and "/labels/" in c.path] == [
        f"{R}/labels/{name}" for name in LABELS
    ]
    patched = bodies(calls, "PATCH", f"{R}/labels/needs-triage")[0]
    assert set(patched) == {"color", "description"}


def test_a_422_on_a_label_that_is_not_already_exists_stops_the_script(
    settings: SettingsFactory,
) -> None:
    run = settings()
    run.gh.fail("POST", f"{R}/labels", 422, "Validation Failed", {"errors": [{"code": "invalid"}]})

    result = run.apply()

    assert result.returncode != 0
    assert "422" in result.stderr


def test_each_security_setting_is_sent_on_success(settings: SettingsFactory) -> None:
    run = settings()

    run.apply()

    calls = [(c.method, c.path, c.body) for c in run.gh.calls()]
    for expected in SECURITY_CALLS.values():
        assert expected in calls


@pytest.mark.parametrize("status", [403, 422])
@pytest.mark.parametrize("feature", list(SECURITY_CALLS))
def test_a_security_setting_that_the_plan_does_not_allow_is_skipped_and_the_rest_still_run(
    settings: SettingsFactory, feature: str, status: int
) -> None:
    run = settings()
    method, path, body = SECURITY_CALLS[feature]
    message = PLAN_LIMIT if status == 403 else "Validation Failed"
    run.gh.fail(method, path, status, message, when=body)

    result = run.apply()

    assert result.returncode == 0, result.stderr
    assert f"skipped: {feature}" in result.stdout
    calls = [(c.method, c.path, c.body) for c in run.gh.calls()]
    assert [
        call for key, call in SECURITY_CALLS.items() if key != feature and call not in calls
    ] == []
    assert bodies(run.gh.calls(), "POST", f"{R}/rulesets")


@pytest.mark.parametrize("automerge", ["native", "sweep"])
@pytest.mark.parametrize("name", list(BASE_CHECKS))
def test_the_ruleset_has_every_rule_and_requires_the_checks(
    settings: SettingsFactory, name: str, automerge: str
) -> None:
    run = settings(languages=[] if name == "none" else [name], automerge=automerge)

    run.apply()

    body = ruleset_body(run.gh.calls())
    assert body["name"] == "default-branch"
    assert body["target"] == "branch"
    assert body["enforcement"] == "active"
    assert body["conditions"] == {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}
    assert body["bypass_actors"] == [
        {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}
    ]
    rules = {rule["type"]: rule.get("parameters") for rule in body["rules"]}
    assert set(rules) == {"deletion", "non_fast_forward", "pull_request", "required_status_checks"}
    assert rules["pull_request"] == {
        "required_approving_review_count": 0,
        "dismiss_stale_reviews_on_push": False,
        "require_code_owner_review": False,
        "require_last_push_approval": False,
        "required_review_thread_resolution": False,
        "allowed_merge_methods": ["squash"],
    }
    checks = rules["required_status_checks"]
    assert checks["strict_required_status_checks_policy"] is False
    assert checks["required_status_checks"] == [
        {"context": check, "integration_id": 15368} for check in expected_checks(name, automerge)
    ]


def test_the_ruleset_is_created_when_none_has_the_name(settings: SettingsFactory) -> None:
    run = settings()
    run.gh.set_state(rulesets=[{"id": 7, "name": "other", "body": {}}], next_id=8)

    run.apply()

    calls = run.gh.calls()
    assert len(bodies(calls, "POST", f"{R}/rulesets")) == 1
    assert [c.path for c in calls if c.method == "PUT" and "rulesets" in c.path] == []


def test_the_ruleset_is_updated_by_its_id_when_one_has_the_name(settings: SettingsFactory) -> None:
    run = settings()
    run.gh.set_state(
        rulesets=[
            {"id": 7, "name": "other", "body": {}},
            {"id": 9, "name": "default-branch", "body": {}},
        ],
        next_id=10,
    )

    run.apply()

    calls = run.gh.calls()
    assert bodies(calls, "POST", f"{R}/rulesets") == []
    assert len(bodies(calls, "PUT", f"{R}/rulesets/9")) == 1


def test_the_ruleset_lookup_pages_through_the_list_without_a_body(
    settings: SettingsFactory,
) -> None:
    run = settings()

    run.apply()

    (lookup,) = [c for c in run.gh.calls() if c.path == RULESETS]
    assert "--paginate" in lookup.flags
    assert "--input" not in lookup.flags


def test_a_second_run_changes_nothing(settings: SettingsFactory) -> None:
    run = settings()
    run.apply()
    first_state = run.gh.state()
    first = run.gh.writes()
    run.gh.forget_calls()

    result = run.apply()

    assert result.returncode == 0, result.stderr
    second = run.gh.writes()
    # A label POST of the second run is refused as already_exists, and a PATCH follows it.
    # The ruleset gets a PUT to its ID and no second POST.
    assert bodies(second, "POST", f"{R}/rulesets") == []
    assert len(bodies(second, "PUT", f"{R}/rulesets/1")) == 1
    others = [c for c in second if "/labels" not in c.path and "rulesets" not in c.path]
    first_others = [c for c in first if "/labels" not in c.path and "rulesets" not in c.path]
    assert [c.body for c in others] == [c.body for c in first_others]
    second_state = run.gh.state()
    assert second_state["labels"] == first_state["labels"]
    assert second_state["rulesets"] == first_state["rulesets"]
    assert second_state["repo"] == first_state["repo"]


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", RULESETS), ("POST", f"{R}/rulesets")],
    ids=["the lookup", "the write"],
)
def test_a_403_on_the_ruleset_with_native_exits_and_names_sweep(
    settings: SettingsFactory, method: str, path: str
) -> None:
    run = settings(automerge="native")
    run.gh.fail(method, path, 403, PLAN_LIMIT)

    result = run.apply()

    assert result.returncode != 0
    assert "sweep" in result.stderr


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", RULESETS), ("POST", f"{R}/rulesets")],
    ids=["the lookup", "the write"],
)
def test_a_403_on_the_ruleset_with_sweep_is_reported_and_skipped(
    settings: SettingsFactory, method: str, path: str
) -> None:
    run = settings(automerge="sweep")
    run.gh.fail(method, path, 403, PLAN_LIMIT)

    result = run.apply()

    assert result.returncode == 0, result.stderr
    assert "skipped: ruleset" in result.stdout


@pytest.mark.parametrize("status", [404, 500])
@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", RULESETS), ("POST", f"{R}/rulesets"), ("PATCH", R)],
    ids=["ruleset lookup", "ruleset write", "merge settings"],
)
def test_any_other_failure_exits_with_the_error(
    settings: SettingsFactory, method: str, path: str, status: int
) -> None:
    run = settings(automerge="sweep")
    run.gh.fail(method, path, status, "boom")

    result = run.apply()

    assert result.returncode != 0
    assert f"HTTP {status}" in result.stderr


def test_auto_merge_that_stays_off_fails_native(
    settings: SettingsFactory,
) -> None:
    native = settings(automerge="native")
    native.gh.set_state(ignore=["allow_auto_merge"])

    result = native.apply()

    assert result.returncode != 0
    assert "sweep" in result.stderr
    assert "allow_auto_merge" in result.stdout + result.stderr


def test_auto_merge_that_stays_off_is_reported_for_sweep_and_does_not_fail(
    settings: SettingsFactory,
) -> None:
    run = settings(automerge="sweep")
    run.gh.set_state(ignore=["allow_auto_merge"])

    result = run.apply()

    assert result.returncode == 0, result.stderr
    assert "allow_auto_merge" in result.stdout + result.stderr


def test_the_stand_in_rejects_paginate_with_input(tmp_path: Path) -> None:
    gh = GhStub(tmp_path / "bin")

    result = subprocess.run(
        ["gh", "api", "--paginate", "--input", "-", "repos/o/r/rulesets"],
        input="{}",
        env={**os.environ, **gh.env()},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "--paginate" in result.stderr


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", RULESETS),
        ("POST", f"{R}/rulesets"),
        ("PUT", f"{R}/vulnerability-alerts"),
        ("PATCH", R),
    ],
    ids=["ruleset lookup", "ruleset write", "security setting", "merge settings"],
)
@pytest.mark.parametrize(
    "message", ["API rate limit exceeded", "Must have admin rights to Repository."]
)
@pytest.mark.parametrize("automerge", ["native", "sweep"])
def test_a_403_that_is_not_a_plan_limit_stops_the_script(
    settings: SettingsFactory, automerge: str, message: str, method: str, path: str
) -> None:
    run = settings(automerge=automerge)
    run.gh.fail(method, path, 403, message)

    result = run.apply()

    assert result.returncode != 0
    assert "skipped" not in result.stdout
    assert message in result.stderr
    assert "sweep" not in result.stderr


def test_the_error_of_a_feature_call_names_the_method_and_the_path(
    settings: SettingsFactory,
) -> None:
    run = settings()
    run.gh.fail("PUT", f"{R}/vulnerability-alerts", 500, "boom")

    result = run.apply()

    assert result.returncode != 0
    assert f"PUT {R}/vulnerability-alerts:" in result.stderr


def test_a_422_on_the_ruleset_write_stops_the_script(settings: SettingsFactory) -> None:
    run = settings(automerge="sweep")
    run.gh.fail("POST", f"{R}/rulesets", 422, "Validation Failed")

    result = run.apply()

    assert result.returncode != 0
    assert "HTTP 422" in result.stderr
