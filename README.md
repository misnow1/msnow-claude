# msnow-claude

Development standards for my repos, applied by a bootstrap command.
See issue #2 for the spec.

`docs/github-settings.md` describes the GitHub settings file.

`bootstrap apply TARGET` writes the standards into a repo. An empty repo also gets the first commit and the GitHub step. Use `--dry-run` to see the files and the GitHub plan first, and `--state FILE` to read the GitHub state from a file in a dry run. `docs/adr/0004-apply-runs-github-for-empty-repos.md` explains the rules.

The template gives each repo a `Makefile` with one `check` entry point, a pre-commit config and a file-length check. A CI workflow runs the check, and the GitHub settings file requires it. `docs/adr/0005-file-length-with-scc-in-pre-commit.md` explains the check.

## Status line

`statusline/statusline.sh` is a status line for Claude Code. It is personal tooling, not part of the bootstrap, and the bootstrap does not copy it into target repos. It needs `bash` 3.2 or later, `git` and `jq` 1.6 or later.

To use it, set `statusLine` in `~/.claude/settings.json` to the absolute path of the script:

```json
"statusLine": { "type": "command", "command": "/path/to/msnow-claude/statusline/statusline.sh" }
```

Context use shows in green below 70%, yellow from 70% and red from 90%. Set `STATUSLINE_COMPACT=1` for a narrow layout. In a herdr pane the compact layout is the default.

In a herdr pane, the script also sends context use to the herdr sidebar. It keeps a small cache for this in `$XDG_RUNTIME_DIR/statusline`, or in `~/.cache/statusline` when `XDG_RUNTIME_DIR` is not set.
