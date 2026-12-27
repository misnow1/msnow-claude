# Docs checks and the pull request title check

The template adds two docs checks to each repo, and this note starts with them: `markdownlint` and `links`. Each one is a job of `shared.yml` and a required check. Each one also runs in `make check` and in the pre-commit hook. This note records the choices that are hard to see from the files.

It amends ADR 0005, ADR 0006, ADR 0009 and ADR 0010. Ticket #38 asks for these checks. Later pull requests of that ticket add the prose check and the pull request title check to this note.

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

`make length`, `make markdownlint` and `make links` share one recipe. It lists the tracked files and the untracked files that git does not ignore, and runs `pre-commit run <target> --files …`. The hook of markdownlint-cli2 has the id `markdownlint-cli2`, so the config gives it the alias `markdownlint`. Both hooks match `\.md$` and leave out the folders `vendor`, `_vendor`, `third_party` and `node_modules`, as the length hook does. Third-party files are not ours to fix. Neither hook gets a symlink to a Markdown file, because pre-commit passes only regular files by default. lychee would resolve the links of such a file from the folder of the symlink, and report a link that is right.

`check` runs the three targets. The first run of `make check` in a clone now downloads Node and the packages of markdownlint-cli2 through pre-commit, and the lychee binary through the script. Later runs use the caches.

## No exempt list for these two checks

ADR 0006 says that a new check gets an exempt list. These two checks get none. The fix for an old doc is cheap, and a list adds a script, tests and a CI step for each check. The STE prose check of the same ticket does get a list, because an old doc can fail it in many places.

## Limits we accept

- Dependabot cannot update the lychee version, its sums or the Node version. A change to the template moves them, and `copier update` carries the change to each repo.
- Dependabot does update the `rev` of markdownlint-cli2, because the config now has a hook from a remote repo. A patch update merges with no review, as in ADR 0010. The hook runs on the machine of each developer.
- pre-commit downloads Node with `nodeenv`, and TLS is the only protection. The direct dependencies of markdownlint-cli2 have exact versions in its `package.json`. The install resolves the dependencies of those from ranges, because npm ignores the lockfile of an installed package. Node is pinned, and no compile step exists, so the risk is lower than the one that ended the first design for lychee.
- Both tools read each file name as a glob. A tracked `.md` file with one of `( ) { } [ ] * ?` in its name can be skipped with no error. markdownlint-cli2 0.25.0 lints nothing for `a (b).md` and `x{1,2}.md`, and lychee skips `[draft].md`. Nothing checks for this. A fix needs a wrapper hook that escapes each name.
- CI checks out no submodules. A link into a submodule passes on a machine with the submodule and fails in CI.
- The hook of lychee reads `lychee.toml` of the repo when it exists, so a repo can change its options.
