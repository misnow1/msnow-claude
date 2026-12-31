# Docs checks and the pull request title check

The template adds three docs checks to each repo: `markdownlint`, `links` and `prose`. Each one is a job of `shared.yml` and a required check. Each one also runs in `make check` and in the pre-commit hook. This note records the choices that are hard to see from the files.

It amends ADR 0005, ADR 0006, ADR 0008, ADR 0009 and ADR 0010. Ticket #38 asks for these checks. The title check and the commit message hook came last, on 2026-12-30.

## markdownlint checks one rule

`.markdownlint-cli2.yaml` sets `default: false` and turns on MD034, which bans a bare URL. The other rules stay off. An old doc then has one cheap thing to fix: put the URL in a link, in angle brackets or in code. The default rules would fail most old docs, for example on line length and on the first heading, and that needs an exempt list.

A markdownlint config file of the repo can change the rules. At the root, it replaces `.markdownlint-cli2.yaml`. In a folder, it applies to that folder. Nothing checks for this.

## lychee checks links offline

The hook runs `lychee --offline --no-progress --root-dir .`. It checks relative links and files in the repo. It ignores `http`, `https` and `mailto` links. A required check that calls other sites can fail with no change in the pull request. A site can be down, or it can answer 429. ADR 0009 keeps `python-audit` out of the required checks for the same reason.

`--root-dir .` makes a link such as `/docs/a.md` resolve from the root of the repo. GitHub does this too. Without the option, lychee reports such a link as an error. Hooks run from the root of the repo, so the relative path is right. We tested this with lychee 0.24.2.

lychee does not check the fragment of a link, and it skips links in code blocks.

## lychee runs from a pinned binary

`scripts/lychee` runs lychee 0.24.2. When the cache has no binary, the script downloads the release build for the machine. It checks the sha256 of the download against a sum in the script. Then it moves the binary into the cache. A wrong sum, a failed download and an unknown platform each fail and leave no binary. The Linux builds are static (musl), so they run on any distribution. The cache is in the pre-commit cache folder.

The first design used a pre-commit hook with `language: rust` and the dependency `cli:lychee:0.24.2`. A test during the review of this change showed two faults:

- pre-commit runs `cargo install` with no `--locked`, and its code has no option for it. Each cold build picks the newest dependencies. With pre-commit 4.7.0 and Rust 1.92.0, the build failed because `cargo-platform` 0.3.5 needs Rust 1.97. CI always builds cold, so the required `links` check would fail in each repo at the same time, with no change in any pull request.
- In a Docker VM with 2 GB of memory, the kernel killed the compile of lychee.

The upstream hook of lychee downloads a prebuilt binary, but it pipes an install script from an unpinned branch into `bash`. The script of the template pins the sums instead.

## Each target runs the hook of its own id

`make length`, `make markdownlint`, `make links` and `make prose` share one recipe. It lists the tracked files and the untracked files that git does not ignore, and runs `pre-commit run <target> --files …`. The hook of markdownlint-cli2 has the id `markdownlint-cli2`, so the config gives it the alias `markdownlint`. The hooks `links`, `markdownlint-cli2` and `prose` match `\.md$` and leave out the folders `vendor`, `_vendor`, `third_party` and `node_modules`, as the length hook does. Third-party files are not ours to fix. No hook gets a symlink to a Markdown file, because pre-commit passes only regular files by default. lychee would resolve the links of such a file from the folder of the symlink, and report a link that is right.

`check` runs the four targets. The first run of `make check` in a clone now downloads Node and the packages of markdownlint-cli2 through pre-commit. The scripts download the lychee binary and `ste-lint.py`. uv downloads Python 3.13 when the machine has none. Later runs use the caches.

## No exempt list for markdownlint and links

ADR 0006 says that a new check gets an exempt list. These two checks get none. The fix for an old doc is cheap, and a list adds a script, tests and a CI step for each check. The prose check does get a list, because an old doc can fail it in many places.

## The prose check runs a pinned linter

`scripts/check-prose` runs `scripts/ste-lint` on each Markdown file. `ste-lint` runs `ste-lint.py` of the msnow plugin, the file that the `unslop` skill uses. Only its hard findings fail. They are a sentence of more than 25 words, a semicolon and a list item that ends with a conjunction.

The script downloads the file from one commit of this repo, through a raw URL. It checks the sha256 of the download against a sum in the script. Then it moves the file into the pre-commit cache folder. The script runs it with `uv run --no-project --python 3.13`, so the machine needs no Python of its own.

Ticket #38 asks CI to check out this repo at a pinned SHA. The hook and `make prose` need the linter too, so a checkout in CI alone is not enough. One download with one pin serves all three.

ADR 0008 leaves the marketplace of this repo with no pin, and the plugin follows the head of the default branch on each machine. The linter has a pin because a required check must give the same result on each run.

`ste-lint` exits 3 when it cannot install the linter. The statuses 0, 1 and 2 come from the linter. A Python crash also exits 1, so `check-prose` counts status 1 as a finding only when the output has the summary line of the linter. Each other result fails the file, listed or not.

## The prose check has an exempt list

`.prose-lint-exempt` follows the rules of `.file-length-exempt`. A listed file that now passes, or that is gone, fails the check. The `prose` job runs `make exempt-shrinks` with `EXEMPT_LIST=.prose-lint-exempt`, so CI fails a pull request that adds a line. This runs in every repo, because the job is in `shared.yml`.

The list is for old prose. Markdown that is not prose, such as a generated changelog, goes in the `exclude` of the `prose` hook. So does a file whose front matter fails the linter, such as a skill with a long `description`.

## The title check is a workflow of its own

A squash merge uses the pull request title as the commit title. `pull-request.yml` runs `amannn/action-semantic-pull-request` on it, and `pull-request-title` is a required check.

The workflow runs on `opened`, `edited`, `synchronize` and `reopened`. Only this workflow runs on `edited`, so an edit of the description does not run the code checks again. `synchronize` is needed because a required check must report on each new head.

The job can only read pull requests, and it has no checkout. The action reads the current title from the API. So the workflow has no `concurrency` group, because the sweep counts a cancelled check as not green.

The check has no exempt list. A title is not an old file, so an old repo has nothing to fix.

## The commit message hook

The pre-commit config has the hook `conventional-pre-commit` at the `commit-msg` stage, pinned to a commit. CI does not check commit messages. A squash merge replaces them with the title, which CI does check.

The hook runs without `--strict`, so a `fixup!` commit and a merge commit pass.

## The live check

On 2026-12-30 we ran the template with the answer `native` on a public scratch repo.

- A bad title failed the check and blocked the merge. A rename passed it on the same head, and the shared checks did not run again.
- A Dependabot patch pull request passed the title check and merged by itself.
- We turned auto-merge on with the web button under a bad title, and then renamed the pull request. GitHub merged it with the old bad title.
- With `gh pr merge --auto` and no `--subject`, GitHub stored no title, and the merge used the new one.

## Limits we accept

- Dependabot cannot update the lychee version, its sums or the Node version. A change to the template moves them, and `copier update` carries the change to each repo.
- Dependabot does update the `rev` of markdownlint-cli2, because the config now has a hook from a remote repo. A patch update merges with no review, as in ADR 0010. The hook runs on the machine of each developer.
- pre-commit downloads Node with `nodeenv`, and TLS is the only protection. The direct dependencies of markdownlint-cli2 have exact versions in its `package.json`. The install resolves the dependencies of those from ranges, because npm ignores the lockfile of an installed package. Node is pinned, and no compile step exists, so the risk is lower than the one that ended the first design for lychee.
- markdownlint-cli2 and lychee read each file name as a glob. A tracked `.md` file with one of `( ) { } [ ] * ?` in its name can be skipped with no error. markdownlint-cli2 0.25.0 lints nothing for `a (b).md` and `x{1,2}.md`, and lychee skips `[draft].md`. Nothing checks for this. A fix needs a wrapper hook that escapes each name.
- CI checks out no submodules. A link into a submodule passes on a machine with the submodule and fails in CI.
- The hook of lychee reads `lychee.toml` of the repo when it exists, so a repo can change its options.
- A change to `ste-lint.py` in the plugin reaches the template repos only after a change to the pin in `scripts/ste-lint`. Nothing checks that the pin is the newest.
- A pin with a new or stricter hard rule cannot add old files to `.prose-lint-exempt` when the base branch already has the list. The update pull request must fix them.
- The linter reads YAML front matter, HTML comments, inline HTML and entities such as `&amp;` as prose.
- `ste-lint` checks the sum only at the download. A cached file that is damaged later can pass each doc. CI downloads the file again, and `pre-commit clean` removes the cache.
- The exempt list parsing is in three scripts: `check-file-length`, `check-exempt-shrinks` and `check-prose`.
- The web button for auto-merge stores the title of the merge box. A later rename passes the check, but the stored title still reaches the default branch. A person can also edit that title. The check sees neither.
- The title check runs for every author. A `Revert "…"` title from the GitHub button fails, so rename it to `revert: …`.
- The hook and the title check differ. The hook accepts `Feat:`, limits the characters of a scope and needs a blank line before the body.
- `git revert` and `git cherry-pick` skip the hook.
- A Dependabot patch update of the hook or of the title action merges with no review. The hook runs on developer machines. The token of the action can only read pull requests.
- pre-commit builds the hook with `pip`, and the build dependencies have no pin. This runs only on developer machines, never in CI.
- After a title check fails and then passes, the pull request keeps both results. The sweep reads each result, so it holds such a pull request.
- The sweep needs each check that is present to pass, not a given list of checks. So a pull request with only a passing title check can look green. This can happen when another workflow never starts. We did not reproduce it.

Changed by ADR 0012 on 2026-12-28: `ste-lint` downloads `ste-lint.py` from `andrewthetechie/andrew-skills` and not from this repo. A change to the `ste-lint.py` of the plugin no longer affects the check. An upstream change reaches the template repos only through a new pin. Nothing checks that the pin is the newest.

Changed by ADR 0012 on 2026-12-28: the plugin no longer holds `unslop` or its `ste-lint.py`.
