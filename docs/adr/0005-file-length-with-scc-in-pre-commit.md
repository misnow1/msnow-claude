# Check file length with scc in a pre-commit hook

A bootstrapped repo checks file length with `scc`, and a pre-commit `local` hook runs it. The hook has `language: golang`, installs the pinned `scc` module with `go install`, and sets `language_version` so pre-commit downloads that Go version. Without the setting, pre-commit uses any Go on the machine, and `GOTOOLCHAIN` is not `local`. `make length` runs the hook through `uvx` with a pinned pre-commit version, a pinned Python version and a pinned `--exclude-newer` timestamp. So the commit hook, CI and an agent share one install path, and nobody needs Docker or a Go install.

For this check, the hook is the shared definition. The spec says that hooks, CI and agents call the same Make targets. Here the order is the reverse, because the hook installs `scc`, and a hook that called `make length` would recurse. The hooks of the other checks call their Make targets, and they use `language: unsupported`. That language needs pre-commit 4.4.0, so the config sets this as its minimum version.

A repo with no detected language gets a hook with `language: unsupported`, and not a golang hook. pre-commit installs the environment of each selected hook before it filters files, so a golang hook would download Go to check nothing.

`make length` gives pre-commit the files that git tracks and the untracked files that git does not ignore. A new long file then fails `make check` before its commit. `pre-commit run --all-files` sees only tracked files. The cost is that a local run can check an untracked file that CI never sees, such as build output. `AGENTS.md` tells agents to add build output to `.gitignore`. A failed `git ls-files` fails the target, so the check cannot pass with no files in silence. The target gives each path a `./` prefix with `printf`, so pre-commit never reads a name such as `-o` as an option.

The script `scripts/check-file-length` runs `scc` for one file at a time. It finds the `Code` column in the CSV header and reads that field by its position from the end of the row. A path can hold a comma, and the numeric fields after the path never do. The script fails when `scc` prints no row. This happens for a file type that `scc` does not know. The script also fails when the count is not a number. A check that cannot count must not pass. When an executable Python script with no extension has a shebang, `identify` tags it as Python. pre-commit passes it to the script, and `scc` counts it from the shebang. The script skips an empty file, a file that is gone, and a generated file. It prints a line for each generated file. A generated file has a comment in its first 10 lines. The comment matches the Go convention, the protoc and grpc header, or `@generated`. A bare "do not edit" comment does not exempt a file.

`scc` counts code lines only. It counts a Python docstring that starts a line as a comment. The limit is 500 code lines, and `AGENTS.md` states it. The complexity limits are 10 for Ruff and for `cyclop`, and 15 for Clippy. The Python, Go and Rust tickets enforce the complexity limits in their own tool configs.

We accept these limits:

- pre-commit downloads the Go archive from `dl.google.com` and checks no checksum. TLS is the only protection. Go's checksum database does cover the `scc` module. A later change can use `actions/setup-go` with `language_version: system`.
- `uvx --exclude-newer` makes the dependencies of pre-commit resolve the same way each time. The UTC timestamp moves only when someone edits the Makefile.
- `pre-commit install` records the path of the `uvx` environment in `.git/hooks`. After `uv cache clean`, the hooks need `make hooks` again.
- The shared CI workflow runs on `push` to `main` and on each pull request. A repo with another default branch still gets the pull request run. The pull request checks of #13 go in a separate `pull-request.yml`. Their `on:` needs the `edited` type, and the code checks must not rerun when someone edits the description.
- The settings file `.github/bootstrap.yml` stays a static file until #10 adds the job names of a language. #10 then renames it to `bootstrap.yml.jinja`. Changed by part 9b of #9 on 2026-11-24: the file is `bootstrap.yml.jinja` from the start, because #10, #11 and #12 can run in parallel. The settings file, the pre-commit config and the shared workflow each have one comment slot for each ticket. A ticket adds its lines below its own slot and keeps the slot, so git does not see a conflict between two tickets.
- The shared workflow has no `merge_group` trigger. A repo that turns on a merge queue must add one. The runner is `ubuntu-latest`, as in this repo's own workflow, so the image floats. The setup-uv cache is off, because the job caches nothing that it needs.

The 500-line limit applies to the test files of a repo too. At the time of this decision, two test files of this repo have more than 500 code lines. #18 must split them before it applies the limit here.

Changed by ADR 0006 on 2026-12-25:

- `CONTRIBUTING.md` states the 500-line limit and the `.gitignore` advice that this ADR places in `AGENTS.md`. `AGENTS.md` is a short pointer.
- The settings file `.github/bootstrap.yml.jinja`, the Go and Rust tickets (#11 and #12) and their slot comments go away. The slot labels in the template name old tickets. Ticket #36 replaces #10, and ticket #38 replaces #13 and #14.
- The title check of #38 replaces the pull request checks of #13. It still goes in `pull-request.yml` and still needs the `edited` type. The size check is dropped.
- Ticket #34 deletes the CLI tests. The two test files with more than 500 code lines are among them, so no ticket needs to split them.

Changed by ticket #36 on 2026-12-25:

- The check reads an exempt list, `.file-length-exempt`, from the repo root. A listed file may stay above the limit. The list can only shrink. The check fails for a listed file that now passes, and for a listed file that is gone. A pull request cannot add a line. `make exempt-shrinks` compares the list with the base commit of the pull request, and the `file-length` job runs it. The job checks out the full history for this reason. `check` does not run it, because only CI has a base commit.
- The list has two limits. A pull request can create the list when the base branch has none. So the first bootstrap of an existing repo can pass its own check. A pull request that deletes the list lets a later pull request create it again. The check does not look for this. It could, because CI has the full history. But the first bootstrap and a re-creation look the same from the base commit. A rule against re-creation needs a decision that this ticket did not make.
- The length check sees only the files that the hook passes to it. Both the "now passes" rule and the "is gone" rule run only when the hook runs the script. A listed file that the hook does not cover never fails. This includes a file of another type, a file in a vendor folder, and each file of a repo with no language. A commit that changes only the list does not run the hook, and CI catches the problem. The list says to list only files that the check covers. No tool checks this rule. Pre-commit filters files by type and splits them into batches. So the script cannot know which entries it never saw.

Changed by ADR 0011 on 2026-12-26: `make length`, `make markdownlint` and `make links` share one recipe. It runs `pre-commit run <target> --files …` with the same list of files and the same `./` prefix. The hook `length` matches by its id, and the hook of markdownlint-cli2 matches by its alias `markdownlint`. These hooks install or run their own tool, so, as for `length`, the hook is the shared definition and its target calls pre-commit.
