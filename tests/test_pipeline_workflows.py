"""The shared CI workflow, the rules for the required checks, and the uv pins."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_ROOT, FixtureTemplate
from pipeline_support import (
    LANGUAGE_SETS,
    NOT_REQUIRED,
    expected_checks,
    rendered_repo,
    required_checks,
    triggers_of,
    workflow_problems,
)

PIN = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
ONLY_PR = "on:\n  pull_request:\n"


def workflow(on: str = ONLY_PR, job: str = "", uses: str = PIN, name: str = "file-length") -> str:
    """The text of a workflow with one job. `job` holds extra keys of the job, indented by 4."""
    return (
        f"name: W\n{on}jobs:\n  {name}:\n    name: {name}\n    runs-on: ubuntu-latest\n{job}"
        f"    steps:\n      - uses: {uses}\n      - run: make length\n"
    )


def test_a_workflow_that_follows_every_rule_has_no_problem() -> None:
    assert workflow_problems({"a.yml": workflow()}, ["file-length"]) == []


@pytest.mark.parametrize(
    ("files", "required", "problem"),
    [
        (
            {"a.yml": workflow(), "b.yml": workflow()},
            ["file-length"],
            "job name used twice: file-length",
        ),
        ({"a.yml": workflow()}, ["other"], "required check without a job: other"),
        (
            {"a.yml": workflow(job="    strategy:\n      matrix:\n        os: [a, b]\n")},
            ["file-length"],
            "required job file-length uses a matrix",
        ),
        (
            {"a.yml": workflow(on="on:\n  pull_request:\n    paths: ['src/**']\n")},
            ["file-length"],
            "required job file-length: pull_request has a paths filter",
        ),
        (
            {"a.yml": workflow(on="on:\n  pull_request:\n    branches: [main]\n")},
            ["file-length"],
            "required job file-length: pull_request has a branches filter",
        ),
        (
            {"a.yml": workflow(on="on:\n  pull_request:\n    types: [opened, edited]\n")},
            ["file-length"],
            "required job file-length: pull_request types lack reopened, synchronize",
        ),
        (
            {"a.yml": workflow(on="on:\n  push:\n    branches: [main]\n")},
            ["file-length"],
            "required job file-length has no pull_request trigger",
        ),
        (
            {"a.yml": workflow(on="on: push\n")},
            ["file-length"],
            "required job file-length has no pull_request trigger",
        ),
        (
            {
                "a.yml": "on:\n  pull_request:\njobs:\n  file-length:\n"
                "    uses: org/repo/.github/workflows/w.yml@"
                "0123456789012345678901234567890123456789\n"
            },
            ["file-length"],
            "required job file-length uses a reusable workflow",
        ),
        (
            {"a.yml": workflow(uses="actions/checkout@v7")},
            ["file-length"],
            "action not pinned to a full SHA: actions/checkout@v7",
        ),
        (
            {"a.yml": workflow(uses="actions/checkout@3d3c42e")},
            ["file-length"],
            "action not pinned to a full SHA: actions/checkout@3d3c42e",
        ),
        ({"a.yml": workflow()}, [], "no required checks"),
        (
            {"a.yml": workflow(on="on:\n  pull_request:\n    paths-ignore: ['docs/**']\n")},
            ["file-length"],
            "required job file-length: pull_request has a paths-ignore filter",
        ),
        (
            {"a.yml": workflow(on="on:\n  pull_request:\n    branches-ignore: [dev]\n")},
            ["file-length"],
            "required job file-length: pull_request has a branches-ignore filter",
        ),
        (
            {"a.yml": workflow(on="on:\n  pull_request:\n    types: opened\n")},
            ["file-length"],
            "required job file-length: pull_request types lack reopened, synchronize",
        ),
        (
            {"a.yml": workflow(job="    if: github.event_name == 'push'\n")},
            ["file-length"],
            "required job file-length has an if condition",
        ),
        (
            {"a.yml": workflow(job="    continue-on-error: true\n")},
            ["file-length"],
            "required job file-length has continue-on-error",
        ),
        (
            {"a.yml": workflow(job="    strategy: ${{ fromJSON(vars.S) }}\n")},
            ["file-length"],
            "required job file-length uses a matrix",
        ),
    ],
    ids=[
        "a duplicate name",
        "a required name with no job",
        "a matrix",
        "a paths filter",
        "a branches filter",
        "types without synchronize",
        "no pull_request trigger",
        "a string trigger",
        "a reusable workflow",
        "an action with a tag",
        "an abbreviated SHA",
        "no required check",
        "a paths-ignore filter",
        "a branches-ignore filter",
        "types as one string",
        "an if condition",
        "continue-on-error",
        "a matrix as an expression",
    ],
)
def test_each_rule_reports_its_violation(
    files: dict[str, str], required: list[str], problem: str
) -> None:
    assert workflow_problems(files, required) == [problem]


@pytest.mark.parametrize(
    "on",
    [
        "on: pull_request\n",
        "on: [push, pull_request]\n",
        "on:\n  pull_request:\n    types: [opened, edited, synchronize, reopened]\n",
    ],
    ids=["a string", "a list", "types with all three needed"],
)
def test_other_forms_of_the_trigger_pass(on: str) -> None:
    assert workflow_problems({"a.yml": workflow(on=on)}, ["file-length"]) == []


def test_an_action_pinned_by_a_docker_digest_passes() -> None:
    digest = "docker://alpine@sha256:" + "a" * 64

    assert workflow_problems({"a.yml": workflow(uses=digest)}, ["file-length"]) == []


def test_a_job_that_is_not_required_may_use_a_matrix() -> None:
    matrix = workflow(job="    strategy:\n      matrix:\n        os: [a, b]\n", name="python-test")

    assert workflow_problems({"a.yml": workflow(), "b.yml": matrix}, ["file-length"]) == []


def test_an_unpinned_action_in_a_job_that_is_not_required_is_reported() -> None:
    loose = workflow(uses="actions/checkout@v7", name="python-test")

    problems = workflow_problems({"a.yml": workflow(), "b.yml": loose}, ["file-length"])

    assert problems == ["action not pinned to a full SHA: actions/checkout@v7"]


def test_a_job_key_given_twice_is_reported() -> None:
    text = workflow()
    twice = text + text[text.index("  file-length:") :]

    assert workflow_problems({"w.yml": twice}, ["file-length"]) == [
        "w.yml: key used twice: file-length"
    ]


@pytest.mark.parametrize("automerge", ["native", "sweep"])
@pytest.mark.parametrize("name", LANGUAGE_SETS)
def test_the_generated_workflows_follow_the_rules_for_the_required_checks(
    tmp_path: Path, released: FixtureTemplate, name: str, automerge: str
) -> None:
    target = rendered_repo(tmp_path, released, LANGUAGE_SETS[name], automerge)

    files = {
        path.name: path.read_text()
        for path in sorted((target / ".github" / "workflows").glob("*.y*ml"))
    }
    # The ruleset of the settings script names the required checks. Each one must be a job.
    required = required_checks(target)

    assert required == expected_checks(name, automerge)
    assert workflow_problems(files, required) == []
    # The other way round: a job that the ruleset does not require is on the list of exceptions.
    # A new job then fails here until the script requires it.
    jobs = {
        job.get("name", job_id)
        for text in files.values()
        for job_id, job in yaml.safe_load(text)["jobs"].items()
    }
    assert jobs - NOT_REQUIRED[automerge] == set(required)


WORKFLOWS = REPO_ROOT / "template" / ".github" / "workflows"
# Copier writes this file only when the repo has a language.
FILE_LENGTH = WORKFLOWS / "{% if languages %}file-length.yml{% endif %}"


def test_the_file_length_job_is_not_in_the_shared_workflow() -> None:
    jobs = yaml.safe_load((WORKFLOWS / "shared.yml").read_text())["jobs"]

    assert "file-length" not in jobs
    assert yaml.safe_load(FILE_LENGTH.read_text())["name"] == "File length"


def test_the_file_length_job_calls_the_shared_make_target() -> None:
    steps = yaml.safe_load(FILE_LENGTH.read_text())["jobs"]["file-length"]["steps"]

    assert {"run": "make length"} in steps


def test_the_file_length_job_fetches_the_history_and_checks_that_the_exempt_list_shrinks() -> None:
    steps = yaml.safe_load(FILE_LENGTH.read_text())["jobs"]["file-length"]["steps"]

    checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    assert checkout["with"]["persist-credentials"] is False
    shrink = next(step for step in steps if step.get("run") == "make exempt-shrinks")
    # The base of a pull request, or the commit before a push, comes in through the environment.
    # It is not text in the shell command, so it cannot run as code.
    assert shrink["env"] == {
        "BASE": "${{ github.event.pull_request.base.sha || github.event.before }}"
    }


@pytest.mark.parametrize("job", ["markdownlint", "links", "prose"])
def test_a_docs_job_runs_its_make_target_with_a_pinned_uv_and_no_stored_credentials(
    job: str,
) -> None:
    text = (REPO_ROOT / "template" / ".github" / "workflows" / "shared.yml").read_text()

    definition = yaml.safe_load(text)["jobs"][job]

    assert definition["name"] == job  # the name of the job is the name of the required check
    assert isinstance(definition["timeout-minutes"], int)
    steps = definition["steps"]
    assert {"run": f"make {job}"} in steps
    (checkout,) = [s for s in steps if s.get("uses", "").startswith("actions/checkout@")]
    assert checkout["with"]["persist-credentials"] is False
    (setup,) = [s for s in steps if "setup-uv" in s.get("uses", "")]
    assert set(setup["with"]) == {"version", "enable-cache"}
    assert setup["with"]["enable-cache"] is False


def test_the_prose_job_fetches_the_history_and_checks_that_its_exempt_list_shrinks() -> None:
    text = (WORKFLOWS / "shared.yml").read_text()

    steps = yaml.safe_load(text)["jobs"]["prose"]["steps"]

    checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    shrink = next(step for step in steps if step.get("run") == "make exempt-shrinks")
    # Both values come in through the environment, so neither one can run as code.
    assert shrink["env"] == {
        "BASE": "${{ github.event.pull_request.base.sha || github.event.before }}",
        "EXEMPT_LIST": ".prose-lint-exempt",
    }
    # The check of the files comes first, so a failed check stops the job before the comparison.
    assert steps.index({"run": "make prose"}) < steps.index(shrink)


def test_only_the_prose_job_of_the_shared_workflow_fetches_the_history() -> None:
    text = (WORKFLOWS / "shared.yml").read_text()

    jobs = yaml.safe_load(text)["jobs"]

    for name, job in jobs.items():
        (checkout,) = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        assert ("fetch-depth" in checkout["with"]) == (name == "prose")


TITLE_WORKFLOW = "pull-request.yml"


def test_the_title_workflow_runs_on_a_title_edit_and_on_each_new_head() -> None:
    workflow = yaml.safe_load((WORKFLOWS / TITLE_WORKFLOW).read_text())

    assert triggers_of(workflow) == {
        "pull_request": {"types": ["opened", "edited", "synchronize", "reopened"]}
    }


def test_the_title_job_can_only_read_pull_requests_and_runs_no_code_of_one() -> None:
    workflow = yaml.safe_load((WORKFLOWS / TITLE_WORKFLOW).read_text())

    assert workflow["name"] == "Pull request title"
    assert workflow["permissions"] == {"pull-requests": "read"}
    # A cancelled check is not green for the sweep, so no run cancels another.
    assert "concurrency" not in workflow
    ((job_id, job),) = workflow["jobs"].items()
    assert job_id == job["name"] == "pull-request-title"
    assert isinstance(job["timeout-minutes"], int)
    (step,) = job["steps"]  # no checkout
    assert step["uses"].startswith("amannn/action-semantic-pull-request@")
    assert step["env"] == {"GITHUB_TOKEN": "${{ secrets.GITHUB_TOKEN }}"}
    assert "with" not in step  # the default types are the ones of the commit-msg hook


def test_only_the_title_workflow_runs_on_an_edit_of_a_pull_request() -> None:
    # An edit of the description must not run the code checks again.
    edited = []
    for path in sorted(WORKFLOWS.iterdir()):
        pull_request = triggers_of(yaml.safe_load(path.read_text())).get("pull_request") or {}
        if "edited" in pull_request.get("types", []):
            edited.append(path.name)

    assert edited == [TITLE_WORKFLOW]


PYTHON_JOBS = ["python-audit", "python-lint", "python-test", "python-typecheck"]


def python_workflow(tmp_path: Path, released: FixtureTemplate) -> dict[str, Any]:
    target = rendered_repo(tmp_path, released, ["python"])
    loaded: dict[str, Any] = yaml.safe_load(
        (target / ".github" / "workflows" / "python.yml").read_text()
    )
    return loaded


def test_the_python_workflow_has_exactly_the_four_python_jobs(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    jobs = python_workflow(tmp_path, released)["jobs"]

    assert sorted(job.get("name", job_id) for job_id, job in jobs.items()) == PYTHON_JOBS
    assert all(job_id.startswith("python-") for job_id in jobs)


def test_each_python_job_runs_its_make_target(tmp_path: Path, released: FixtureTemplate) -> None:
    jobs = python_workflow(tmp_path, released)["jobs"]

    runs = {
        job_id: [step["run"] for step in job["steps"] if "run" in step]
        for job_id, job in jobs.items()
    }

    assert runs == {
        "python-lint": ["make python-lint python-format"],
        "python-typecheck": ["make python-typecheck"],
        "python-audit": ["make python-audit"],
        "python-test": ["make python-test"],
    }


def test_the_python_workflow_has_the_least_permission_and_no_stored_credentials(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    workflow = python_workflow(tmp_path, released)

    assert workflow["permissions"] == {"contents": "read"}
    for job_id, job in workflow["jobs"].items():
        checkouts = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        assert len(checkouts) == 1, job_id
        assert checkouts[0]["with"]["persist-credentials"] is False, job_id
        assert isinstance(job["timeout-minutes"], int), job_id


def test_the_python_jobs_that_use_uv_pin_it_and_leave_its_cache_off(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    jobs = python_workflow(tmp_path, released)["jobs"]

    for job_id in ("python-lint", "python-typecheck", "python-audit"):
        (setup,) = [s for s in jobs[job_id]["steps"] if "setup-uv" in s.get("uses", "")]
        assert set(setup["with"]) == {"version", "enable-cache"}, job_id
        assert setup["with"]["enable-cache"] is False, job_id
    assert not [s for s in jobs["python-test"]["steps"] if "setup-uv" in s.get("uses", "")]


def setup_uv_versions(workflows: Path) -> dict[str, str | None]:
    """The `version` input of each setup-uv step, by file and job. A step with none gives None."""
    versions: dict[str, str | None] = {}
    for path in sorted(workflows.glob("*.y*ml")):
        for job_id, job in yaml.safe_load(path.read_text())["jobs"].items():
            for index, step in enumerate(job.get("steps", [])):
                if "setup-uv" in step.get("uses", ""):
                    versions[f"{path.name}:{job_id}:{index}"] = step.get("with", {}).get("version")
    return versions


def image_uv_version(dockerfile: Path) -> str:
    """The uv version in the tag of the uv image of a Dockerfile."""
    text = dockerfile.read_text()
    image = re.search(r"^FROM ghcr\.io/astral-sh/uv:(\d+\.\d+\.\d+)-", text, re.MULTILINE)
    assert image, f"{dockerfile} has no uv image with a version in its tag"
    return image.group(1)


def test_the_image_and_each_workflow_use_the_same_uv_version(
    tmp_path: Path, released: FixtureTemplate
) -> None:
    target = rendered_repo(tmp_path, released, ["python"])
    image_version = image_uv_version(target / "Dockerfile.test")

    versions = {
        f"template/{key}": version
        for key, version in setup_uv_versions(target / ".github" / "workflows").items()
    } | {
        f"ci/{key}": version
        for key, version in setup_uv_versions(REPO_ROOT / ".github" / "workflows").items()
    }

    assert any(key.startswith("template/") for key in versions)
    assert any(key.startswith("ci/") for key in versions)
    # This entry comes after the guards, so it cannot stand in for a setup-uv step of this repo.
    versions["ci/Dockerfile.test"] = image_uv_version(REPO_ROOT / "Dockerfile.test")
    assert versions == dict.fromkeys(versions, image_version)
