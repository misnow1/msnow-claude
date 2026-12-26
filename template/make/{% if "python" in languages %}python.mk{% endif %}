# The Python checks. The tools come from the dev group of the project, so its lockfile pins them.
# `python -m` runs a tool from the project environment. `uv run ruff` falls back to a tool of
# the same name on PATH when the dev group has none, and then a local run and CI can differ.
PIP_AUDIT_VERSION := 2.10.1
PIP_AUDIT := uvx --python 3.13 --exclude-newer 2026-11-21T00:00:00Z pip-audit@$(PIP_AUDIT_VERSION)
PYTHON_RUN := uv run --locked python -m

.PHONY: python-lint python-format python-typecheck python-test python-audit
CHECK_TARGETS += python-lint python-format python-typecheck

python-lint:
	$(PYTHON_RUN) ruff check .

python-format:
	$(PYTHON_RUN) ruff format --check .

python-typecheck:
	$(PYTHON_RUN) mypy

# `python-test` and `python-audit` are not part of `check`. The test needs Docker, and the audit
# needs the network and can fail when a new advisory comes out. CI runs both.
#
# `python-test` shows the build output, so a failed build says why. It removes the image that it
# built, so each run leaves no untagged image behind. The exit status is the one of `docker run`.
python-test:
	@iid=$$(mktemp) || exit 1; \
	trap 'if [ -s "$$iid" ]; then docker rmi "$$(cat "$$iid")" >/dev/null 2>&1; fi; rm -f "$$iid"' EXIT; \
	docker build --iidfile "$$iid" -f Dockerfile.test . || exit 1; \
	docker run --rm "$$(cat "$$iid")"

# `python-audit` audits the whole lockfile, with every extra and every dependency group. The flags
# keep out what pip-audit cannot audit: the project, workspace members, path dependencies and the
# hashes of git dependencies. `--no-deps` is right, because the lockfile lists each dependency.
# pip-audit skips a requirement whose marker is false on the machine that runs it.
python-audit:
	@req=$$(mktemp) || exit 1; trap 'rm -f "$$req"' EXIT; \
	uv export --locked --no-emit-project --no-emit-workspace --no-emit-local --no-hashes \
		--all-extras --all-groups --quiet -o "$$req" || exit 1; \
	$(PIP_AUDIT) --disable-pip --no-deps -r "$$req"
