# Install the bootstrap skill from a plugin marketplace

This repo is also a Claude Code plugin marketplace. The marketplace holds one plugin, which contains only the bootstrap skill. You install the plugin once on each machine. The standards go into each target repo, and the plugin holds the skill. We rejected a script that links the skill into the user skills directory, because each machine then needs a clone of this repo. We rejected running the command with `uvx` and no skill. The skill holds the steps that need judgement, such as conflict merges and the pull request.

Changed by ADR 0006 on 2026-12-25: the plugin also holds the review skill, the reviewer agents, the issue reviewer and `unslop`. The template replaces the command, so the skill runs `copier` and no `uvx` command.

Changed by ADR 0012 on 2026-12-28: the plugin no longer holds `unslop`. Each person installs the skill from its upstream repo.

Changed by ticket #39 on 2026-12-30: the bootstrap skill runs `uvx copier`. The ban on `uvx` meant the old CLI, which ADR 0006 removed.
