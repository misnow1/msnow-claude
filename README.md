# msnow-claude

Development standards for my repos. The repo holds a Copier template in `template/` and a Claude Code plugin in `plugins/msnow/`. Issue #33 is the spec, and `docs/adr/0006-plugin-and-plain-template.md` records the decision.

This repo also uses its own template. `CONTRIBUTING.md` holds its rules, and `make check` runs the static checks. `make python-test` runs the tests in Docker.

To apply the template to a repo, run `/msnow:bootstrap` in Claude Code. The skill works in a fresh clone, merges the files that the project already has, reviews the diff and opens the pull request. Or render the template by hand:

```sh
uvx copier copy gh:misnow1/msnow-claude TARGET
```

A plain command picks the newest version tag, so a change to the template reaches other repos only after a new tag. Run `uvx copier update` for a later version. Copier keeps the edits that the repo made. An update that moves the pin of the STE linter can need doc fixes.

The template gives each repo a `Makefile` with one `check` entry point for the static checks, a pre-commit config and a file-length check. A repo with a language also gets the CI workflow `file-length.yml`. A repo with no language has no CI job for the length check, because the check matches no file. `docs/adr/0005-file-length-with-scc-in-pre-commit.md` explains the check.

With the language `python`, the template also writes these files:

- `ruff.toml` and `mypy.ini`. Ruff has a complexity limit of 10. mypy is strict.
- `make/python.mk`. It adds `python-lint`, `python-format` and `python-typecheck` to `make check`. `make python-test` runs the tests in Docker with a coverage report. `make python-audit` runs `pip-audit` on the lockfile. These two targets are not part of `check`.
- `Dockerfile.test` and `.dockerignore`, for the Docker test.
- `.github/workflows/python.yml`, with the jobs `python-lint`, `python-typecheck`, `python-audit` and `python-test`.
- Two pre-commit hooks that call the lint and format targets.

The Python tools come from the dev group of the project: `ruff`, `mypy`, `pytest` and `pytest-cov`. The project needs a `uv.lock`. The template never changes `pyproject.toml`. `docs/adr/0007-python-tools-in-the-template.md` explains these choices.

Old files that are above the limit go in `.file-length-exempt`. The list can only shrink. The check fails for a listed file that now passes or is gone. In a repo with a language, CI fails a pull request that adds a line. `make exempt-shrinks BASE=<commit>` runs that comparison. `EXEMPT_LIST` names another list, and CI compares `.prose-lint-exempt` in every repo.

Each repo also gets three docs checks. `make markdownlint` runs markdownlint-cli2 with only rule MD034, which bans a bare URL. `.markdownlint-cli2.yaml` holds that setting. `make links` runs lychee offline, so it checks relative links and files and no other site. `scripts/lychee` downloads a pinned lychee binary and checks its sha256. 

`make prose` runs the STE linter, and only its hard findings fail. `scripts/ste-lint` downloads `ste-lint.py` from a pinned commit of [andrewthetechie/andrew-skills](https://github.com/andrewthetechie/andrew-skills) and checks its sha256. `docs/adr/0012-upstream-ste-linter.md` explains that source and its limits. Old files that fail go in `.prose-lint-exempt`, and the list can only shrink. The three targets are part of `make check` and have a job in `shared.yml`. `docs/adr/0011-docs-checks-and-the-title-check.md` explains the choices.

A squash merge uses the pull request title as the commit title. So `pull-request.yml` checks that the title is a Conventional Commit, and its job `pull-request-title` is a required check. A `commit-msg` hook checks the message of `git commit` on your machine. Run `make hooks` once in each clone to install the hooks.

The template also writes these files for each repo:

- `CONTRIBUTING.md`, with the rules for people and agents. It starts with the tools to install. It has the sections Workflow, Agent limits and GitHub settings. It also has the sections Update from the template, Add a language, Definition of done, Review, Writing, Tests, Repeatable changes, and Modules and limits.
- A short `AGENTS.md`, and a `CLAUDE.md` that imports it with `@AGENTS.md`.
- `docs/agents/issue-tracker.md`, `triage-labels.md` and `domain.md`.
- `scripts/github-settings`. It sets the merge method, the labels, the security settings and a ruleset for the default branch through `gh api`. Run it with `sh scripts/github-settings --dry-run --repo OWNER/NAME`, and then without `--dry-run`. A second run changes nothing. A feature that the GitHub plan does not allow is reported and skipped. The Copier question `automerge` takes `native` or `sweep`. With `native`, a plan with no rulesets makes the script exit. `docs/adr/0009-github-settings-script.md` explains the script.
- `.github/dependabot.yml`. It has weekly updates for GitHub Actions and pre-commit, and with Python for `uv` and the test `Dockerfile`. Each entry has one group for patch updates and one for minor updates. A major update gets its own pull request.
- A workflow that merges Dependabot patch updates without a person. The Copier answer `automerge` picks it. With `native`, `dependabot-auto-merge.yml` turns on GitHub auto-merge, and the ruleset makes it wait for the checks. With `sweep`, `automerge.yml` polls for green pull requests and merges them with the secret `PR_UPDATE_TOKEN`. Use `sweep` on a private repo whose plan has no rulesets. `scripts/dependabot-patch-only` holds the rule for both. `docs/adr/0010-dependabot-patch-auto-merge.md` explains the choices.
- `.claude/settings.json`. It sets the model to `opusplan` and turns auto memory off. It also enables the plugins `msnow@msnow-claude` and `mattpocock-skills@mattpocock`. The `mattpocock` marketplace is pinned to a commit.

A plugin that project settings enable does not load until you install it on your machine. First start Claude Code in the repo, accept the folder trust dialog and wait until the session finishes loading. Claude Code then adds the two marketplaces in the background. Then run these commands once for each clone:

```text
claude plugin install msnow@msnow-claude --scope project
claude plugin install mattpocock-skills@mattpocock --scope project
```

`docs/adr/0008-agent-limits-and-plugin-pins.md` explains why the agent limits are prose and why the pin exists.

## Plugin

The plugin `msnow` holds these parts:

- The `bootstrap` skill. It applies the template to a repo or updates it, and runs `scripts/github-settings` after the merge.
- The `review` skill. It starts three reviewers in parallel on a plan or a diff: standards, spec and correctness.
- The agents `standards-reviewer`, `spec-reviewer`, `correctness-reviewer` and `issue-reviewer`. Each sets `model: opus` and has no Edit, Write or NotebookEdit tool. Each can still run Bash. Its prompt asks it to use Bash only to read (ADR 0006).

Install it once on each machine:

```text
/plugin marketplace add misnow1/msnow-claude
/plugin install msnow@msnow-claude
```

Run the review with `/msnow:review`. Do not pass `model` when you start the reviewers, because a `model` parameter on the call overrides `model: opus`. `CLAUDE_CODE_SUBAGENT_MODEL` does not override it, but `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` does.

## The unslop skill

The `unslop` skill comes from [andrewthetechie/andrew-skills](https://github.com/andrewthetechie/andrew-skills), and the plugin holds no copy of it. Install it once on each machine. The command needs Node 22.20 or later:

```sh
npx skills@1.12.2 add andrewthetechie/andrew-skills@a1512fadb4b94deca8251222a5378266aa84e3f7 --skill unslop -g -a claude-code
```

Confirm the install when the command asks. If it then offers the `find-skills` skill, answer no. Run the skill with `/unslop`. `docs/adr/0012-upstream-ste-linter.md` explains the pin and its limits.

## Status line

`statusline/statusline.sh` is a status line for Claude Code. It is personal tooling, not part of the template, and the template does not copy it into target repos. It needs `bash` 3.2 or later, `git` and `jq` 1.6 or later.

To use it, set `statusLine` in `~/.claude/settings.json` to the absolute path of the script:

```json
"statusLine": { "type": "command", "command": "/path/to/msnow-claude/statusline/statusline.sh" }
```

Context use shows in green below 70%, yellow from 70% and red from 90%. Set `STATUSLINE_COMPACT=1` for a narrow layout. In a herdr pane the compact layout is the default.

In a herdr pane, the script also sends context use to the herdr sidebar. It keeps a small cache for this in `$XDG_RUNTIME_DIR/statusline`, or in `~/.cache/statusline` when `XDG_RUNTIME_DIR` is not set.
