# Set the GitHub settings with one script

The template writes `scripts/github-settings`. It sets the merge method, the labels, the security settings and a ruleset for the default branch. This note records the choices that are hard to see from the script.

It amends ADR 0006 and ADR 0007. ADR 0006 says that the ruleset requires the CI checks, and ADR 0007 leaves open whether it requires `python-audit`.

## The script is `sh` and `gh api`

The script needs only `gh`. It sends each setting as a request to the REST API and reads a value back with the `--jq` option of `gh`. It does not need Python, `jq` or a token that the script manages. The other scripts of the template are `sh` too.

A second run changes nothing:

- The script finds the ruleset by its name, `default-branch`, and updates it by its ID. The lookup uses `includes_parents=false`, so a ruleset of an organization does not match.
- The script creates a label. When GitHub answers that it exists, the script updates its colour and description.
- Each other setting is a PATCH or a PUT with the same values.

## The repo is never guessed

A run needs `--repo OWNER/NAME` or `GH_REPO`, and so does a dry run. `gh repo view` and the `{owner}/{repo}` placeholder of `gh api` both use the first of the remotes `upstream`, `github` and `origin` when they cannot ask. In a clone of a fork, the script would then change the settings of the upstream repo. The script prints the repo first, and each path names it.

## The dry run runs no command

`--dry-run` prints each call with its body and each read, marked "(read, not run)". It runs no `gh` command. A step that depends on a read prints both branches. The tests use this output to read the required checks, so the check names and the ruleset cannot drift apart.

## The ruleset

The ruleset targets the default branch. It blocks deletion and force pushes, requires a pull request with no approvals and allows squash only. It requires the checks of the shared workflow and of each language workflow:

- `file-length`, and for Python `python-lint`, `python-typecheck` and `python-test`.
- `python-audit` is not required. It can fail with no change in the pull request, when a new advisory appears or PyPI or OSV is down. A required check that fails for that reason would block every merge, including the Dependabot patch updates. ADR 0007 left this choice open.
- Each required check names the integration ID of GitHub Actions (15368), so no other app can post a status of the same name.
- The strict policy is off. A pull request does not need to be up to date with the base branch.
- The admin role can bypass the ruleset in pull-request mode only. It cannot push straight to the default branch.

The checks come from a Copier answer, so a change to the languages changes them. After `copier update`, run the script again. The `_message_after_update` text of the template says so.

## A 403 or a 422 is a plan limit

GitHub answers 403 for a feature that the plan does not allow, for example rulesets on a private repo of the free plan. The message then says "Upgrade to GitHub" or "make this repository public". For secret scanning, push protection and the other security settings, it can also answer 422. The script reports each of these as "skipped" and goes on.

A 403 with another message stops the script. A rate limit and a missing permission both answer 403, and a skip would hide them. A plan limit that uses new wording therefore stops the script until someone adds the wording to `plan_limit`. The bodies of these calls do not change and the tests check them, so a 422 means a plan limit and not a wrong body.

Any other failure prints the error and stops the script with a non-zero exit code.

Two cases need the answer `sweep`:

- A 403 on the ruleset. Native auto-merge needs a required check to wait for, so it cannot work without a ruleset. With `native`, the script exits and tells the user to run `copier update` and answer `sweep`.
- A plan that refuses or ignores `allow_auto_merge`. The script reads the setting back, because GitHub can ignore the change with no error. With `native`, it exits at the end.

## Limits we accept

- The script tells a plan limit from a missing permission only by the wording of the message. A user without admin rights gets an error at the first call, the PATCH of the merge settings.
- The script owns the ruleset `default-branch`. A run replaces its rules, so a rule that a user adds there is lost. A user puts own rules in a ruleset with another name.
- The script does not remove a setting that a later version of the template drops. It also does not remove a label or a check that the user added.
- The script runs only on a repo where the user is an admin, and only when the user runs it. An agent needs the user to approve each change to GitHub settings (ADR 0008).

Changed by ADR 0011 on 2026-12-26: the ruleset also requires `markdownlint` and `links`. Both are jobs of the shared workflow.

Changed by ticket #55 on 2026-12-27: the ruleset requires `file-length` only for a repo with a language. The workflow `File length` holds that job. The comment of the script, the "GitHub settings" section of `CONTRIBUTING.md` and `_message_after_update` now say to run the script after an update that changes `REQUIRED_CHECKS`. They also say to run it from the update branch before the merge. A removed check that the ruleset still requires blocks the merge for anyone who cannot bypass the ruleset. If the update closes without a merge, the user runs the script again from the default branch.

Changed by ADR 0011 on 2026-12-27: the ruleset also requires `prose`, a job of the shared workflow.

Changed by ADR 0011 on 2026-12-30: the ruleset also requires `pull-request-title`, a job of the workflow `Pull request title`.

Changed by ticket #51 on 2027-01-01: with the answer `native`, the ruleset also requires `guard`, a job of the workflow `Dependabot auto-merge`. So a change of the `automerge` answer changes the required checks too. Run the script again after such a change.
