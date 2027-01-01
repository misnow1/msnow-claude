# Keep the agent limits as prose and pin third-party plugins

The template writes `CONTRIBUTING.md`, which lists what an agent does without asking and what needs the user. Its settings also enable two plugins. This note records two choices that are hard to see from the files.

It amends ADR 0006. That ADR says that the project settings declare the plugin, so a new machine gets it. The settings enable the plugin, but each user must still install it.

## The agent limits are prose

`CLAUDE.md` of this repo prefers a tool to a written rule. The agent limits break that preference on purpose. A permission rule for a Bash command is easy to go around. An agent can run the same action through a script, a wrapper or another tool. A rule for each path also makes the settings long and hard to review. So the template writes no `permissions` rule for the limits.

Claude Code asks before most Bash commands, which adds a second barrier. This holds only while nobody adds allow rules or changes the permission mode.

## Third-party marketplaces are pinned to a commit

The settings pin the `mattpocock` marketplace. The `ref` is the commit of the tag `v1.3.2`. A plugin can bring hooks and MCP servers that run commands with the rights of the user. The pin stops a new commit of a third-party repo from reaching each repo that uses the template. The pin is a commit and not a tag, because a tag can move. The plugin has the source `./` in its marketplace, so the marketplace pin covers the plugin.

`msnow-claude` has no pin. The user owns it, and the plugin and the template ship together.

A bump of the pin is a change to the template. Dependabot cannot update it, and `copier update` carries the new pin to each repo.

## Limits we accept

- No ruleset exists until ticket #37 lands and someone runs `scripts/github-settings`.
- A repo whose GitHub plan allows no rulesets never gets one. The agent limits are then the only rule against a push to the default branch.
- The ruleset blocks only a push, a force push and a deletion of the default branch. It does not block a merge, auto-merge, a tag, a release, a deletion outside git or a change to the settings.
- The pin needs a manual bump. A Claude Code older than 2.1.324 cannot load a marketplace that a commit pins.
- The pin does not hold on a machine where a marketplace named `mattpocock` is already registered with no pin. In a test, the install kept the head of the default branch, and a marketplace update did not change it. The machine of the repo owner is in this state. `claude plugin marketplace list --json` shows the `ref` of each marketplace. The docs do not say whether an interactive session replaces the unpinned source with the pinned one.
- A plugin that project settings enable does not load until someone installs it on the machine. The install commands fail at first. Claude Code adds the marketplaces in the background, and only after the user accepts the folder trust dialog in an interactive session. `CONTRIBUTING.md` gives the order.

Changed by ADR 0011 on 2026-12-27: the marketplace of `msnow-claude` still has no pin. The template pins one file of this repo, `ste-lint.py`, to a commit and a sha256.

Changed by ADR 0012 on 2026-12-28: the template downloads `ste-lint.py` from `andrewthetechie/andrew-skills` and not from this repo. It still pins the file to a commit and a sha256.

Changed by ticket #39 on 2026-12-31: the preference for a tool is now in `CONTRIBUTING.md` of this repo, and `CLAUDE.md` only imports `AGENTS.md`.
