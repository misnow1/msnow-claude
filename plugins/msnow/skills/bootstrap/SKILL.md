---
name: bootstrap
description: Apply the msnow-claude Copier template to a GitHub repo, or update a repo that already uses it, and open the pull request. Use when the user wants to bootstrap a repo, apply or update the development standards, or move to a newer template version.
---

# Bootstrap or update a repo

All the writing happens in a **fresh clone**. Copier overwrites and deletes files with no check for ignored files or for local edits that Git hides. A fresh clone holds only committed files, so the user's working folder stays as it is. This holds for a first copy and for an update.

The template is `gh:misnow1/msnow-claude`. A plain Copier command picks its newest tag.

## 1. Check the repo

Read only. Run `git fetch`, and check the default branch on GitHub, because the fresh clone holds that branch. `BRANCH` is its name.

Stop with its reason when one of these is true:

- The repo has no GitHub remote.
- A Python project has no committed `uv.lock` (`git ls-tree origin/BRANCH uv.lock` prints nothing). Name `uv.lock`, and offer to move the project to `uv` in a separate pull request.
- A `.copier-answers.yml` names another template than `gh:misnow1/msnow-claude` in `_src_path`. Ask the user.

A repo with no `.copier-answers.yml` takes the first copy path. A file that names `gh:misnow1/msnow-claude` takes the update path.

Tell the user about each of these, and ask how to go on:

- Uncommitted changes, and commits that are not on the default branch. The fresh clone holds neither.
- A Python project with no `ruff`, `mypy`, `pytest` or `pytest-cov` in its dev group, or with no test. Offer to add them on the bootstrap branch.

Then read what the default branch requires: `gh api repos/OWNER/NAME/rulesets`, each ruleset by its id, and `gh api repos/OWNER/NAME/branches/BRANCH/protection`. A required check that no new workflow reports blocks the bootstrap pull request. Tell the user each such check now.

## 2. Pick the answers

- `languages`: find them in the repo, and confirm them with the user. The only choice today is `python`.
- `automerge`: ask for `native` or `sweep`. A private repo on a plan with no rulesets needs `sweep`.

On the update path, the recorded answers are the default. Ask only about what changes.

## 3. Make the fresh clone

Clone the GitHub repo into a new folder outside the working folder. Do each later step there. Create a branch.

Then copy the notes that are specific to this repo from `CLAUDE.md` and `AGENTS.md` into a file outside the clone. Done when each rule and fact that the template does not write is in that file.

## 4. Run Copier

For a first copy, with the answers of step 2. A repo with no language passes `'languages=[]'`.

```sh
uvx copier copy --defaults --overwrite --data 'languages=["python"]' --data automerge=native gh:misnow1/msnow-claude .
```

For an update, pass `--data` for each answer that changes:

```sh
uvx copier update --defaults
```

Done when `_commit` in `.copier-answers.yml` is `v0.2.0` or later. An older tag holds another layout.

## 5. Merge the project's lines back

- After a copy, read `git diff` for each tracked file that Copier replaced, and put the lines of the project back.
- After an update, resolve each conflict marker.
- Move the old settings of Ruff and mypy into `ruff.toml` and `mypy.ini`. They can be in `[tool.ruff]` or `[tool.mypy]` of `pyproject.toml`, in `.ruff.toml`, in `.mypy.ini` or in `setup.cfg`. Then delete the old table or file, because it overrides the new file or is hidden by it.
- When both sides have a real claim, ask the user.

Done when each removed line of the diff is back, moved, or dropped for a reason that you can state.

## 6. Place the notes

Add each saved note to `AGENTS.md` or `CONTRIBUTING.md`, or drop it when the template already holds the rule. `AGENTS.md` is a short pointer, so a rule goes to `CONTRIBUTING.md`. A note that names `CLAUDE.md` as the home of rules now names `CONTRIBUTING.md`.

Show the user a table of each note and its new place. List each old rule that the template reverses, such as who can open a pull request.

## 7. Check for ignored files

```sh
git ls-files -z --cached --others | git check-ignore --no-index -z --stdin | tr '\0' '\n'
```

Name each path to the user. `git add` leaves a new ignored file out of the pull request. Ask before `git add -f`. A later `git pull` in the working folder overwrites a local ignored file at the same path, so the user copies that file first.

## 8. Run the checks

Run `make check`, and `make python-test` for Python. Fix each failure. An old file that fails a new check can go in its exempt list. A first copy creates the lists, and a later change can only shrink them.

Done when both commands pass.

## 9. Review and open the pull request

1. Commit with a Conventional Commit message.
2. Run `/msnow:review`. Give each reviewer the absolute path of the fresh clone and the base branch `BRANCH`. The spec is the user's request, so give the spec reviewer its text in place of an issue number. When the user prefers an issue, file it after they approve it.
3. Push the branch, and open the pull request with the review result under Evidence.

With `sweep`, tell the user to create the secret `PR_UPDATE_TOKEN`. Give the token rules of the section GitHub settings in `CONTRIBUTING.md`.

An update can change `REQUIRED_CHECKS` in `scripts/github-settings`. Then run the script from the update branch before the merge, as step 10 shows. Without this run, the ruleset waits for a check that no workflow reports.

## 10. After the merge

The ruleset must name only checks that the default branch reports, so the settings of a first copy wait for the merge. Run this from a clean copy of the default branch, and show the output:

```sh
sh scripts/github-settings --dry-run --repo OWNER/NAME
```

Run it without `--dry-run` only after the user approves. Then list the other rulesets of the repo, because their rules apply too.
