# Merge Dependabot patch updates with one rule

The template writes `.github/dependabot.yml` and one of two workflows that merge Dependabot patch updates without a person. This note records the choices that are hard to see from the files.

It amends ADR 0007. That ADR says that the tag of the uv image lets Dependabot follow the image.

## One rule for both paths

`scripts/dependabot-patch-only` decides whether a pull request may merge. It exits 0 to merge and 1 to hold. A pull request merges only when it has at least one update and each update is `version-update:semver-patch`.

- The mode `types` reads one update type for each line. The native workflow gives it the metadata of `dependabot/fetch-metadata`.
- The mode `commits` reads the commit messages of the pull request, each ended by the character 0x1e. The sweep gives it those. A message with no `updated-dependencies` entry counts as an update with no type, so a commit of a person holds the pull request.
- The rule holds an update with no type. A Docker tag bump and a digest refresh have no type, so a person merges them.
- The script reads a last line that has no newline, and it holds a blank line. A plain `while read` loop would drop that line, and a "patch, then minor" input could merge.

## The native path

`dependabot-auto-merge.yml` turns on GitHub auto-merge. Auto-merge then waits for the required checks of the ruleset from ADR 0009. It has two jobs, `guard` and `auto-merge`.

- The trigger is `pull_request`. The first design used `pull_request_target`, because that event runs the workflow file of the base branch. GitHub blocks that event on public repos by default. A workflow with it fails with `startup_failure` until the owner sets an Actions policy that allows it. A live run on a public repo showed this. A policy that allows the event loosens a default for the whole repo, so the template does not ask for it.
- A `pull_request` run uses the workflow file of the merge commit of the pull request. A Dependabot bump of `dependabot/fetch-metadata` or `actions/checkout` would then run its new version with a write token, before anyone reviews it. The `guard` job stops that. It uses no action and reads the pull request through `gh api`. It holds a pull request that changes `dependabot-auto-merge.yml` or `scripts/dependabot-patch-only`. A renamed file counts under both names. It holds a pull request in three more cases. The file list is empty. The head differs from the head of the event. A commit is not from Dependabot. The metadata action reads only the first commit, so the guard checks each commit.
- The `auto-merge` job has `needs: guard` and runs only when the guard sets `safe` to `true`. A skipped job runs no action, so the new version never starts. Dependabot changes only the `uses:` lines, so it cannot change the text of the guard.
- Both jobs need `contents: write` and `pull-requests: write`. The guard turns auto-merge off for a held pull request. The workflow has `contents: read`, and each job adds the rest.
- `gh pr merge --auto` merges a clean pull request at once. So the `auto-merge` job first reads `rules/branches/<base>`. When no rule requires a status check, it holds the pull request. This covers a repo where nobody has run `scripts/github-settings` yet.
- The job passes `--match-head-commit`, with the commit that the metadata step read. A newer head does not inherit the decision.
- A held pull request gets `gh pr merge --disable-auto`. A last step with `if: failure()` in each job does the same. GitHub keeps auto-merge on when Dependabot pushes a new head. So the guard of the new head must turn it off.
- The ruleset requires the `guard` check. So a new head cannot merge before the guard passes, and the guard turns auto-merge off for a head that it holds. The `guard` job has no job-level `if`, because [GitHub counts a skipped job as a success](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks). For a pull request of a person it sets `safe` to `false` and passes with no call.
- A hold that turns auto-merge off passes the guard, so a person can merge the held pull request. The guard fails when `gh pr merge --disable-auto` fails on a hold. It also fails when it cannot read the head, the commits or the files. A guard that cannot read the pull request must not pass. A person then runs the job again.
- A repo that changes its answer from `sweep` to `native` has open pull requests with no `guard` check. Each one waits until a new push or a reopen. We did not test this.
- The merge uses `GITHUB_TOKEN`. GitHub does not start the push workflows for a push by that token. So the push to the default branch has no CI run of its own. We accept this, because the pull request already passed the same checks.

## The sweep path

`automerge.yml` is a port of `automerge.yml` of `filename-parser3`. It is for a private repo whose plan has no rulesets. GitHub auto-merge cannot work there.

- It runs after `Shared checks` and `Python checks`, every six hours, and on request. The names are the `name:` of the workflows. A test fails when a workflow with a required check is missing from the list.
- It merges a pull request only when the author is Dependabot, the pull request is not a draft, and it has no conflict. It must have at least one check, and each check must finish with a pass. Each commit must also have the author `dependabot[bot]`. The rule script then reads the messages.
- It differs from the original in these ways.
  - It has no `labeled` trigger and no `automerge` label path, so it cannot merge a pull request of a person.
  - It has no hold for Docker, because the rule holds each update with no type.
  - It passes `--match-head-commit` with the head that it classified.
  - It fails when the secret `PR_UPDATE_TOKEN` is empty. The original only warned.
  - It checks the author of each commit.
  - It reads the default branch of the repo, where the original has `main`.
  - It has no checkout and no action, as the next bullets explain.
  - It removes its own check from the rollup by workflow name. It also removes a check that is named `sweep` and has no workflow name. The original removes each check named `sweep`.
- The read step uses `GITHUB_TOKEN`, and the merge step uses `PR_UPDATE_TOKEN`. A merge with `GITHUB_TOKEN` does not start the workflows on the default branch. `CONTRIBUTING.md` gives the manual steps to create the token.
- The workflow has no `uses:` line. Dependabot bumps `uses:` lines. A bump of an action in this workflow could merge with no review. That action would then run before the merge step, and it could take `PR_UPDATE_TOKEN`. A review of the first design found this. The classify step reads the rule script from the default branch through `gh api`, because it has no checkout.
- The workflow has no `pull_request_target` trigger and runs no code of a pull request.

## The Dependabot config

- Updates are weekly. Each ecosystem has a patch group and a minor group, so a held minor does not block the patches. A major update gets its own pull request. The commit prefix is `chore` with the scope, so the title is a Conventional Commit.
- The ecosystems are `github-actions` and `pre-commit`. With the language Python, they are also `uv` and `docker`. `Dockerfile.test` exists only for Python, and a Python repo needs a `uv.lock` for the `uv` entry.
- The `pre-commit` entry finds nothing until the config has a hook from a remote repo. Today it has only local hooks. Ticket #38 adds the `conventional-pre-commit` hook.
- The `docker` entry ignores each version update of the uv image: major, minor and patch. The tag of `Dockerfile.test` and the `version:` input of each `setup-uv` step must match. A test in this repo checks it, but a target repo does not get that test. Dependabot cannot change the workflows in the same pull request. So uv moves only through `copier update`. The ticket asked to ignore major and minor only. We also ignore patch, because a patch of the image drifts from the workflows in the same way.

## Limits we accept

- A digest refresh of the uv image has no update type. The workflows hold it, and a person merges it.
- The `auto-merge` job holds a head with an update that is not a patch. It runs after the guard, and a failed `--disable-auto` there does not fail a check. So a pull request with auto-merge on, whose new head gains a minor update, can merge first. This can happen when the last required check finishes before that job turns auto-merge off, or when that call fails.
- The sweep needs a token that expires. Someone must create a new one before the date.
- The `workflow_run` trigger may not give the secret to a run that a Dependabot pull request caused. The live check did not settle this. The schedule still sweeps every six hours.
- The sweep reads the first 100 open pull requests of the default branch.
- A patch update of an action that the native workflow uses changes `dependabot-auto-merge.yml`. The guard holds that pull request, with each other update in the same group. A person merges it.

## The live check

We ran the template on two scratch repos, one public with the answer `native` and one private on the free plan with the answer `sweep`. Dependabot accepted `dependabot.yml` on both. On each it opened one patch pull request and one minor pull request, with the planned titles and group names.

- **Native, public repo.** The patch pull request for `actions/checkout` merged by itself after the required check passed. The minor pull request for `astral-sh/setup-uv` stayed open, and the log says that the update is not a patch. The first design, with `pull_request_target`, ended in `startup_failure` on this repo. That is why the trigger is now `pull_request` with the `guard` job.
- **Sweep, private repo.** The run named the patch pull request as ready and held the minor one. The merge failed until the token had write access to contents and pull requests. A manual run of the workflow then merged the patch pull request.
- **Workflows permission.** The token had write access to contents and pull requests only. With it, a manual probe merged a pull request that changed a workflow file. So the token does not need the permission Workflows.
- **Not settled.** A merge from the `workflow_run` trigger did not happen, because Dependabot opened no second patch pull request. We do not know whether a `workflow_run` run gets the secret.
- **Free plan.** On the private repo, the settings script skipped the ruleset, secret scanning and `allow_auto_merge`, as designed. The answer `native` there exits 1 and names `sweep`.

Changed by ADR 0011 on 2026-12-26: the pre-commit config now has a hook from a remote repo, `markdownlint-cli2`. So the `pre-commit` ecosystem finds it, and a patch update of it merges with no review. The hook runs on developer machines through `make check`.

Changed by ticket #55 on 2026-12-27: the sweep also runs after the workflow `File length`. The `workflows:` list names a workflow that a repo may not have, as it already does for `Python checks`. A trigger on a workflow that does not exist never fires.

Changed by ADR 0011 on 2026-12-30: the sweep also runs after the workflow `Pull request title`. The pre-commit config now has the `conventional-pre-commit` hook, and a patch update of it merges with no review.

Changed by ticket #51 on 2027-01-01: the ruleset requires the `guard` check for the answer `native`. The `guard` job lost its job-level `if`, and its hold no longer ignores a failed `--disable-auto`.
