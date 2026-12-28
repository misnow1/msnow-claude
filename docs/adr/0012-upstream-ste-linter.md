# The STE linter comes from its upstream repo

The prose check of the template ran a `ste-lint.py` that it downloaded from this repo. That file is a copy of the linter in [andrewthetechie/andrew-skills](https://github.com/andrewthetechie/andrew-skills). This note records the move to the upstream repo.

It amends ADR 0008 and ADR 0011.

## Decision

`scripts/ste-lint` downloads `skills/unslop/scripts/ste-lint.py` from the upstream repo. It pins one commit and one sha256. The hook, `make prose` and the CI job all run this script, so they use the same file.

The plugin keeps its copy of `unslop` for now. Ticket #65 removes it.

The script also sets `PYTHONIOENCODING=utf-8`. The pinned linter has a rule that prints the em dash that it finds. In a locale such as Latin-1, Python cannot encode the dash and exits 1. A doc with no hard finding then fails.

## Why

- The check gets the linter from its source, so it depends on no copy that must stay in step.
- The plugin can drop its copy, because the check no longer depends on it.
- The pin keeps the result the same on each run.

The new pin adds advisory rules and advisory words to the older copy. It changes no hard rule, so the same docs pass and fail.

## Limits we accept

- CI depends on a repo that we do not control. If someone deletes it or makes it private, each run with a cold cache fails. CI is always cold. A rename can fail too.
- The sum stops a changed file, but it does not keep the file available.
- The pin needs a manual bump, because Dependabot cannot update it. `copier update` carries the bump to each repo.
- Nothing checks that the pin is the newest upstream commit.
- Until ticket #65, the copy in the plugin has fewer advisory rules than the check.
