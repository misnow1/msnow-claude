# The STE linter and the `unslop` skill come from their upstream repo

The prose check of the template ran a `ste-lint.py` that it downloaded from this repo. That file was a copy of the linter in [andrewthetechie/andrew-skills](https://github.com/andrewthetechie/andrew-skills). This note records the move to the upstream repo. It also records that the plugin no longer holds a copy of the `unslop` skill.

It amends ADR 0003, ADR 0006, ADR 0008 and ADR 0011.

## Decision

`scripts/ste-lint` downloads `skills/unslop/scripts/ste-lint.py` from the upstream repo. It pins one commit and one sha256. The hook, `make prose` and the CI job all run this script, so they use the same file.

The plugin holds no copy of `unslop`. Each person installs the skill from upstream once on each machine and runs it as `/unslop`. The install command is in `README.md`. It pins the CLI, and it pins the skill to the commit of the linter. A test fails when the commit in `README.md` or in the template `CONTRIBUTING.md` differs from the commit of the linter pin.

The script also sets `PYTHONIOENCODING=utf-8`. The pinned linter has a rule that prints the em dash that it finds. In a locale such as Latin-1, Python cannot encode the dash and exits 1. A doc with no hard finding then fails.

## Why

- The check gets the linter from its source, so it depends on no copy that must stay in step.
- The copy in the plugin was older than the upstream skill. It also lacked the MIT notice of the upstream repo.
- The pin keeps the result the same on each run.

The new pin adds advisory rules and advisory words to the older copy. It changes no hard rule, so the same docs pass and fail.

## Limits we accept

- CI depends on a repo that we do not control. If someone deletes it or makes it private, each run with a cold cache fails. CI is always cold. A rename can fail too.
- The sum stops a changed file, but it does not keep the file available.
- The pin needs a manual bump, because Dependabot cannot update it. `copier update` carries the bump to each repo.
- Nothing checks that the pin is the newest upstream commit.
- `/msnow:unslop` no longer exists. A repo that someone rendered earlier names it until someone runs `copier update`.
- `skills update` keeps a pinned skill at its commit. Each person runs the install command again after a bump of the pin.
- An install with no pin follows the default branch.
- The command updates only the Claude Code copy. Other agents that share `~/.agents/skills` keep their old copy.
