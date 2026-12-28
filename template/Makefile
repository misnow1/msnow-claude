PRE_COMMIT_VERSION := 4.7.0
PRE_COMMIT := uvx --python 3.13 --exclude-newer 2026-11-21T00:00:00Z pre-commit@$(PRE_COMMIT_VERSION)
CHECK_TARGETS :=

.DEFAULT_GOAL := check
.PHONY: check hooks length markdownlint links prose exempt-shrinks

# Each language adds make/<language>.mk. It appends its targets to CHECK_TARGETS.
# The includes come before `check:` because make expands prerequisites when it reads the rule.
-include $(sort $(wildcard make/*.mk))
CHECK_TARGETS += length markdownlint links prose

check: $(CHECK_TARGETS)

hooks:
	$(PRE_COMMIT) install

# `make length`, `make markdownlint`, `make links` and `make prose` each run the pre-commit hook of
# the same id, because the hook installs the tool or gives it its files. markdownlint-cli2 has the
# alias markdownlint for this. So a hook cannot call its own target, which would recurse. List
# tracked and untracked files that git does not ignore, so a new long file or a new bad doc fails
# before its commit. A failed `git ls-files` fails the target. The lists go through temp files,
# because a shell drops NUL bytes in `$(...)`. Each path gets a `./` prefix, so pre-commit never
# reads a name such as `-o` as an option.
length markdownlint links prose:
	@tmp=; list=; trap 'rm -f "$$tmp" "$$list"' EXIT; tmp=$$(mktemp) || exit 1; list=$$(mktemp) || exit 1; \
	git ls-files -z --cached --others --exclude-standard >"$$tmp" || exit 1; \
	if [ ! -s "$$tmp" ]; then echo "$@: no files"; exit 0; fi; \
	xargs -0 printf './%s\0' <"$$tmp" >"$$list" || exit 1; \
	xargs -0 $(PRE_COMMIT) run $@ --files <"$$list"

# `make exempt-shrinks BASE=<commit>` fails when the change adds a line to an exempt list. The list
# is .file-length-exempt, or the value of EXEMPT_LIST. CI runs it for each list: the file-length
# job (file-length.yml, in a repo with a language) and the prose job (shared.yml, with
# EXEMPT_LIST=.prose-lint-exempt). `check` does not run it, because only CI has a base commit. The
# recipe reads BASE and EXEMPT_LIST from the environment of the shell, so a value with quotes is
# never shell text. Make passes them from its command line to the recipe in the same way.
exempt-shrinks:
	@sh scripts/check-exempt-shrinks "$$BASE" "$${EXEMPT_LIST:-.file-length-exempt}"
