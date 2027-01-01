# Contributing

These rules apply to people and agents. CI fails a pull request that breaks a rule marked **(enforced)**. Review checks the rest.

Install these tools before you start:

- `git`, `make`, `uv` and `curl`.
- `gh`, for `scripts/github-settings`.
- Docker, for `make python-test`.

Run `make hooks` once in each clone. It installs the git hooks that check your changes and your commit messages.

The settings in `.claude/settings.json` enable two Claude Code plugins. A plugin does not load until you install it on your machine. Install both once for each clone:

1. Start Claude Code in the repo, and accept the folder trust dialog. Wait until the session finishes loading. Claude Code then adds the two marketplaces in the background.
2. Run these commands:

```text
claude plugin install msnow@msnow-claude --scope project
claude plugin install mattpocock-skills@mattpocock --scope project
```

Before step 1, the commands fail because the marketplaces are not known yet. If they still fail after step 1, run `CLAUDE_CODE_SYNC_PLUGIN_INSTALL=1 claude -p /usage` once, and run the commands again.

The prose rules use the `unslop` skill from [andrewthetechie/andrew-skills](https://github.com/andrewthetechie/andrew-skills). Install it once on each machine, not for each clone. The command needs Node 22.20 or later:

```sh
npx skills@1.12.2 add andrewthetechie/andrew-skills@a1512fadb4b94deca8251222a5378266aa84e3f7 --skill unslop -g -a claude-code
```

Confirm the install when the command asks. If it then offers the `find-skills` skill, answer no. An update from the template can change the commit in this command. Run the command again after such an update.

## Workflow

- Every change reaches the default branch through a pull request.
- Each pull request has one purpose. You can revert it alone.
- Keep refactors and behaviour changes in separate pull requests.
- A ticket can take more than one pull request. Put `Closes #N` only in the pull request that meets the ticket. In the others, write `Part of #N`.
- Write no closing keyword near a number that the pull request does not close. GitHub reads the keyword even after "does not".
- Write the title as a Conventional Commit, because a squash merge uses it as the commit title **(enforced)**.
- Write each commit message as a Conventional Commit. The `commit-msg` hook checks the message of `git commit`. CI does not check it.
- After you rename a pull request that has auto-merge on, turn auto-merge off and on again. The web button stores the title when you turn auto-merge on.
- Write the body with `/mattpocock-skills:pr`.
- Report an unrelated problem, and offer to file it. Do not fix it in the same pull request.
- An agent merges only when the user asks.

## Agent limits

Without asking, an agent can:

- read the repo, edit files, and run checks and tests
- commit, and push a feature branch without force
- open a pull request

Deleting a tracked file in a commit counts as an edit.

An agent needs the user to approve each of these:

- Merge a pull request, including turning on auto-merge.
- Push to the default branch.
- Force push to any branch.
- Publish a release, a tag or a package.
- Delete anything that git cannot restore: untracked or ignored files, uncommitted changes, a branch, an issue, a release or a repo.
- File or edit an issue that the user did not ask for.
- Change GitHub settings.

When the user is not there, the agent does not take the action. It says in the pull request what waits.

## GitHub settings

`scripts/github-settings` sets the merge method, the labels, the security settings and the ruleset of the default branch. Run it with `sh scripts/github-settings --dry-run --repo OWNER/NAME` first, and then without `--dry-run`. Run it after the first pull request merges. Run it again after an update that changes `REQUIRED_CHECKS` in the script, because the ruleset names those checks. Run it from the update branch before the merge. If you close the update without a merge, run it again from the default branch. The script owns the ruleset `default-branch` and replaces its rules on each run. Put your own rules in a ruleset with another name. A change to GitHub settings needs the user.

## Update from the template

Copier overwrites and deletes files with no check for ignored files, so run it in a fresh clone. Commit and push your changes first, because the clone holds only pushed commits. Then make the clone, and run this command in it:

```text
uvx copier update --defaults
```

The command picks the newest version tag of the template. Review the result, and commit it in a pull request.

## Add a language

Use these steps to add Python to a repo. The checks of a new language are not required until you run `scripts/github-settings` again.

1. Create a branch for the update in a fresh clone.
2. Write a `pyproject.toml` with a dev group that holds `ruff`, `mypy`, `pytest` and `pytest-cov`. Set `requires-python` to the Python version of the test image:

   ```toml
   [project]
   name = "NAME"
   version = "0.0.0"
   requires-python = ">=3.13"

   [dependency-groups]
   dev = ["ruff", "mypy", "pytest", "pytest-cov"]
   ```

3. Add at least one test. pytest fails when it finds no test, and `python-test` is a required check.
4. Run `uv lock`.
5. Commit.
6. Run `uvx copier update --defaults --data 'languages=["python"]'`.
7. Run `make check`. CI runs `python-test`, because `make check` does not.
8. Before the merge, run `sh scripts/github-settings --dry-run --repo OWNER/NAME` from the update branch. Then run it without `--dry-run`. A change to GitHub settings needs the user. If you close the pull request without a merge, run the script again from the default branch.

## Definition of done

- The change meets the acceptance criteria, or the part of the ticket that the pull request names.
- `make check` passes **(enforced)**.
- `make python-test` passes **(enforced)**.
- You ran the real command, or you say in the pull request why you did not.
- The same pull request updates the docs that describe the change: the README, `docs/`, ADRs, `GLOSSARY.md`, this file, comments and help text.
- You finish the review. Its result is under Evidence in the pull request.

## Review

Run `/msnow:review` on each plan before you implement it. Run it again on each diff before you open the pull request. The skill sets the rounds, the severities and the format of the result. Dependabot patch updates need no review.

### What can break

Empty. With no items here, the correctness reviewer uses its own default list. A list here replaces that default, so copy in each default item that you want to keep.

### Extra majors

This repo adds no majors yet. A major is a finding that can cause unauthorized access, data loss or deletion, or exposed secrets. List here the majors that only this repo has.

## Writing

Write docs, comments, commits, pull requests and issues in Simplified Technical English. Use `/unslop`.

- Use 25 words or fewer in a sentence **(enforced)**.
- Use 20 words or fewer in an instruction.
- Do not use a semicolon **(enforced)**.
- Do not end a list item with a conjunction, such as `and` or `or` **(enforced)**.
- Put one idea in each sentence. Use the active voice.
- Use one word for one thing. Use the terms of this project.
- Do not use contractions or dashes between clauses.
- Support each claim with evidence, such as a command and its output or a test. Link to the source of the claim. Say when you did not check a claim.
- Do not write a bare URL. Use a link, angle brackets or code **(enforced)**.
- Each relative link points to a file that exists **(enforced)**.

`make prose` runs the STE linter on each Markdown file. A hard finding fails it and advisory findings do not. The hard findings are the rules above for sentence length, semicolons and conjunctions.

Old files that fail go in `.prose-lint-exempt`. The list can only shrink **(enforced)**. Markdown that is not prose, such as a generated changelog, goes in the `exclude` of the `prose` hook in `.pre-commit-config.yaml`.

## Tests

- Write the failing test first. Use `/mattpocock-skills:tdd`.
- A behaviour change comes with a test. A bug fix comes with a test that fails without the fix.
- Test what the caller sees, at the public interfaces. Do not test which internal function ran.
- Keep tests off the network, the real config and the real data. Use a temporary folder.
- Do not weaken or delete a test to make a change pass. If the expected behaviour changed, say so in the pull request.
- `make python-test` runs pytest in Docker with a coverage report and no minimum.

## Repeatable changes

A repeatable change gives the same result on each run, and someone else can run it again.

- Use a script for a change to data, and for the same edit in more than five files. Do not make these changes by hand or with inline code.
- Use an existing tool first. Otherwise write a standalone script with arguments, a dry run and tests.
- When a change needs judgement, split it. A script writes a worksheet, a person or agent fills in the decisions, and a script applies them.
- Commit the script with the change, and give the command in the pull request. Delete a one-off script in a later pull request.
- Write ordinary code and prose directly. A read-only one-liner for looking around is fine.

## Modules and limits

- Give each module one job that you can state in a sentence.
- Keep the public interface small. Keep decisions apart from disk, network and terminal work.
- Delete replaced code, flags and config in the same pull request.
- `make check` also checks untracked files that git does not ignore, so add build output to `.gitignore`.
- A source file has at most 500 code lines. Blank lines and comments do not count **(enforced)**.
- Old files over the limit go in `.file-length-exempt`. The list can only shrink **(enforced)**.
- A Python function has a cyclomatic complexity of 10 or less **(enforced)**.

## Rules for this repo

- Start each change in plan mode. Get the approval of the user before you implement it.
- Before you file or edit an issue, search for related issues and pull requests. Then have the `msnow:issue-reviewer` agent review it.
- A change to docs or config needs no test.
- A change to the template reaches other repos only after a new version tag. Tag it when other repos need the change. The user approves each tag.
- [ADR 0006](docs/adr/0006-plugin-and-plain-template.md) sets the direction, and issue #33 is the spec.
- This repo has one domain context: one `GLOSSARY.md` and `docs/adr/` at the repo root.

## Project memory

Agent memory stays on one machine. Repo docs move with the repo. Record durable knowledge in the repo, not in agent memory:

- Decisions go in `docs/adr/`.
- Domain terms go in `GLOSSARY.md`.
- Rules for how to work go in `CONTRIBUTING.md`.

## Enforcement

When a tool can check a standard, a tool enforces it. Use linters, formatters, type checkers, hooks, CI jobs and agent definitions with a fixed `model:`. An instruction in `CONTRIBUTING.md` is a request that an agent can interpret or skip. A tool gives the same result on each run. Put a standard in `CONTRIBUTING.md` only when no tool can check it.
