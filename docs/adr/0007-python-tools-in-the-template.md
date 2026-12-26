# Run the Python tools from the project

The `python` language of the template adds Ruff, strict mypy, a Docker test and an audit of the lockfile. This note records four choices that are hard to see from the files.

## Tools come from the dev group of the project

`make/python.mk` runs `uv run --locked python -m ruff`, and the same form for `mypy`. The dev group of the project holds `ruff`, `mypy`, `pytest` and `pytest-cov`, and the lockfile pins them. Dependabot then updates them through `uv.lock`. The template never changes `pyproject.toml`.

`python -m` is on purpose. `uv run ruff` runs a tool of the same name from `PATH` when the dev group has none. A local run can then pass with another version than CI. With `python -m`, a missing tool fails with `No module named ruff`.

Only `pip-audit` is a pinned `uvx` call. It audits the lockfile from outside the project, so the project does not need it. The call pins the version, the Python version and an `--exclude-newer` timestamp, like the pre-commit call in ADR 0005.

## `make check` has the static checks only

`make check` runs Ruff lint, the Ruff format check, mypy and the file-length check. `make python-test` runs the tests in Docker with a coverage report and no minimum. `make python-audit` runs `pip-audit`. CI runs all of them. This repo has the same split between `make check` and `make test`.

The Docker test needs a Docker daemon. This repo runs its own tests in Docker, so a test of the template cannot run that target. The tests use a stand-in for `docker` instead. A person runs the target by hand for each change.

## The template config takes precedence

Ruff reads `ruff.toml` before `[tool.ruff]` in `pyproject.toml`. mypy reads `mypy.ini` before `[tool.mypy]`. So the files of the template hide the existing settings of a project. The bootstrap (ticket #39) must move those settings into the new files. A repo can also keep its own: a later `copier update` merges the edits of the repo.

`mypy.ini` has `explicit_package_bases`, `mypy_path = src` and `exclude_gitignore`. A flat layout and a `src/` layout both work. A `conftest.py` in two folders is not a duplicate module. A build copy that git ignores is not a second module.

## Limits we accept

- `python-audit` can fail with no change in the pull request. A new advisory for a locked package, or an outage of PyPI or OSV, fails it. It is a separate job, so the settings ticket (#37) can choose whether to require it.
- `.dockerignore` leaves out `.git`. A project that takes its version from git (hatch-vcs or setuptools-scm) cannot build in the image. Such a project changes its own `Dockerfile.test`.
- Copier makes an empty `make/` folder in a repo with no language, because the file name inside it renders to nothing. git does not track an empty folder.
- The image `ghcr.io/astral-sh/uv` has a tag and a digest. The tag lets Dependabot follow the image. The digest pins it.
