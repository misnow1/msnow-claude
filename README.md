# msnow-claude

Development standards for my repos. The repo holds a Copier template in `template/`. A Claude Code plugin comes later. Issue #33 is the spec, and `docs/adr/0006-plugin-and-plain-template.md` records the decision.

To render the template into a repo:

```sh
uvx copier copy --vcs-ref HEAD gh:misnow1/msnow-claude TARGET
```

Use `--vcs-ref HEAD` for now, because the tag `v0.1.0` is the old layout. Ticket #39 tags `v0.2.0`. Until then, run `copier update --vcs-ref HEAD` in a repo that you rendered this way. After that tag, Copier picks the newest tag. Copier keeps the edits that the repo made.

The template gives each repo a `Makefile` with one `check` entry point, a pre-commit config and a file-length check. A CI workflow runs the check. `docs/adr/0005-file-length-with-scc-in-pre-commit.md` explains the check.

## Status line

`statusline/statusline.sh` is a status line for Claude Code. It is personal tooling, not part of the template, and the template does not copy it into target repos. It needs `bash` 3.2 or later, `git` and `jq` 1.6 or later.

To use it, set `statusLine` in `~/.claude/settings.json` to the absolute path of the script:

```json
"statusLine": { "type": "command", "command": "/path/to/msnow-claude/statusline/statusline.sh" }
```

Context use shows in green below 70%, yellow from 70% and red from 90%. Set `STATUSLINE_COMPACT=1` for a narrow layout. In a herdr pane the compact layout is the default.

In a herdr pane, the script also sends context use to the herdr sidebar. It keeps a small cache for this in `$XDG_RUNTIME_DIR/statusline`, or in `~/.cache/statusline` when `XDG_RUNTIME_DIR` is not set.
