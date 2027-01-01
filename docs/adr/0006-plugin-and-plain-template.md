# Ship a plugin and a plain Copier template

This repo has two products. A Claude Code plugin holds personal skills, agents and review rules. A plain Copier template sets up a repo. A small skill in the plugin runs `copier` and a GitHub settings script. No custom CLI sits between them.

This decision supersedes ADR 0001 and ADR 0004. It amends ADR 0002, ADR 0003 and ADR 0005.

## Why

The first design was a Python CLI around Copier. It had a planner for GitHub settings, marker sections in `AGENTS.md`, and special logic for an empty repo. After 14 merged pull requests, no target repo used it. The CLI had about 2,300 lines of source and 6,500 lines of tests. Copier already merges template updates with local edits. A `gh api` call that sets a value is safe to run twice, so a planner that compares states adds little.

ADR 0001 asked each target repo to hold its own copy of the skills. That rule caused the marker sections, the update logic and the session-start check. A plugin that each machine installs gives the same result. The project settings declare the plugin, so a new machine gets it.

## Decision

- The plugin lives in `plugins/msnow/`. A marketplace file at the repo root lists it. The marketplace is `msnow-claude` and the plugin is `msnow`, so a project enables `msnow@msnow-claude`. The plugin holds the review skill, the reviewer agents, the issue reviewer, the `unslop` skill and the bootstrap skill. It replaces ADR 0003's rule that the plugin holds only the bootstrap skill.
- The template lives in `template/`. A target repo runs `copier copy` and later `copier update`. Copier's three-way merge keeps edits that the project made. The template writes `CONTRIBUTING.md` for rules, a short `AGENTS.md`, and a `CLAUDE.md` that imports `AGENTS.md`. It has no marker sections.
- GitHub settings come from one template script, which a target repo holds as `scripts/github-settings`. It calls `gh api` and is safe to run again. It skips a feature that the GitHub plan does not allow.
- The ruleset requires the CI checks. Squash is the only merge method.
- Dependabot patch updates merge without a person. Native auto-merge is the default. A repo with no ruleset, such as a private repo on the free plan, uses a polling workflow and a `PR_UPDATE_TOKEN` secret instead.
- An existing repo gets an exempt list for each new check. The list can only shrink.
- Review uses three agents: standards, spec and correctness. Each has `model: opus`. A `review` skill runs them in parallel on a plan or a diff. The correctness agent reads a list of what can break from the repo's `CONTRIBUTING.md`.
- The review has one round. A second round runs only when the first round finds a major. A major that you did not fix stays open, even when you give a reason. An open major goes to the user.
- A major is a finding that can cause unauthorized access, data loss or deletion, or exposed secrets. A repo can add its own majors in `CONTRIBUTING.md`.
- The review result goes under Evidence in the pull request.
- The template supports Python first. Go and Rust come when a repo needs them.
- The last commit that holds the old CLI gets the tag `archive/bootstrap-cli`.

## What we dropped

- The pull request size check. `CONTRIBUTING.md` asks for one purpose in each pull request and a change that you can revert.
- The session-start check, the edit block and `CLAUDE_CODE_SUBAGENT_MODEL`. The reviewer agents set their own model.
- The CI check of the Challenge section, and the severity policy doc for each repo.
- The zizmor and gitleaks jobs. A later ticket can add them. GitHub secret scanning stays in the settings script.

## Limits we accept

- A reviewer agent can run any Bash command. The `tools` field of an agent cannot limit Bash to read-only commands. The agent prompt says to read only. The prompt is a request and not a barrier.
- A bootstrapped repo gets standards only when someone runs `copier update`.
- The plugin and the template share one repo, so a change to one can need a tag for the other.
- The tag `v0.1.0` points to the CLI. Copier picks the newest version tag, so the first tag of the new layout is `v0.2.0`.

Changed by ADR 0008 on 2026-12-26: the project settings enable the plugin, but they do not install it. Each user installs it once for each clone, after they accept the folder trust dialog.

Changed by ADR 0009 on 2026-12-26: the ruleset requires the checks of the shared workflow and of each language workflow, except `python-audit`. The script needs `--repo` or `GH_REPO`.

Changed by ADR 0011 on 2026-12-26: the checks `markdownlint` and `links` have no exempt list. The fix for an old doc is cheap, so the list would cost more than it saves.

Changed by ADR 0012 on 2026-12-28: the plugin no longer holds `unslop`. Each person installs the skill from its upstream repo.

Changed by ADR 0011 on 2026-12-30: the ruleset also requires `pull-request-title`. Its workflow is neither the shared workflow nor a language workflow.

Changed by ticket #39 on 2026-12-30: Copier runs in a fresh clone of the target repo. It overwrites and deletes files with no check for ignored files or for local edits that Git hides.
