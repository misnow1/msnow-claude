# CLAUDE.md

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues on `misnow1/msnow-claude` via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Project memory

Agent memory stays on one machine. Repo docs move with the repo. Record durable knowledge in the repo, not in agent memory:

- Decisions go in `docs/adr/`.
- Domain terms go in `GLOSSARY.md`.
- Rules for how to work go in `CLAUDE.md`.

## Enforcement

When a tool can check a standard, a tool enforces it. Use linters, formatters, type checkers, hooks, CI jobs and agent definitions with a fixed `model:`. An instruction in `CLAUDE.md` is a request that an agent can interpret or skip, but a tool gives the same result on each run. Put a standard in `CLAUDE.md` only when no tool can check it.

## Working in this repo

[ADR 0006](docs/adr/0006-plugin-and-plain-template.md) sets the direction. The spec is issue #33. Its tickets are the sub-issues of #33, and each ticket lists the tickets that block it.

- **Planning.** Start each change in plan mode. Present the plan, have it reviewed as the Review rule says, and get the user's approval before you implement.
- **Tests.** For each code change, write a failing test first. Use `/mattpocock-skills:tdd`. A change to docs or config needs no test.
- **Review.** Review each plan before you implement it, and each diff before you open a pull request. Until the plugin has a `review` skill, start three independent reviewers in parallel with the Agent tool:
  - Standards: does the change follow the written rules of this repo?
  - Spec: does the change do what its issue asks, and nothing more?
  - Correctness: does the change work, and what can it break?

  Set `model` to `opus` for each one. Do not use `subagent_type: "fork"`, because a fork inherits this conversation and ignores `model`. Brief them from `docs/agents/code-review.md` and `.claude/agents/correctness-reviewer.md` in `misnow1/home-network-v3`. Give each the diff or the plan, not your conclusions. Tell each not to edit files. Keep the three reports separate.
  - Each finding has one severity. A `major` is a finding that can cause unauthorized access, data loss or deletion, or exposed secrets. A `minor` is a real problem that is not major. A `nit` is a wording or style problem.
  - Run one round. Fix each finding, or answer it with the reason that you did not fix it.
  - Run a second round only when the first round found a major.
  - A major that you did not fix remains, even when you give a reason. When a major remains, stop and ask the user.
  - When a fix would change the approved plan, stop and ask the user.
  - For a plan, start to implement only after the user decides. For a diff, open the pull request only after the user decides.
- **Issues.** Before you file or edit an issue, search for related issues and pull requests. Then have an independent subagent review the issue or the batch of issues. Start it with `model` set to `opus`, and do not use `subagent_type: "fork"`.
- **Pull requests.** Write the body with `/mattpocock-skills:pr`, and add `Closes #<n>`. Put the review result under Evidence. List each unfixed finding with its severity, and write the user's decision under each remaining major. Keep to one purpose in each pull request. Make a change that you can revert. Put a refactor and a change in behavior in separate pull requests. The title is a Conventional Commit, because GitHub squash-merges the pull request and uses its title as the commit title. Write each commit message as a Conventional Commit too.
- **Prose.** Apply the `unslop` skill to all prose in docs, issues and pull requests. Run its STE linter on each changed Markdown file: `python3 <unslop skill directory>/scripts/ste-lint.py FILE`. The skill shows its base directory when it loads. Fix each hard finding. Advisory findings do not block.
