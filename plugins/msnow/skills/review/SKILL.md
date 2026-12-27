---
name: review
description: Review a plan or a diff with three independent Opus reviewers (standards, spec and correctness), then fix or answer each finding. Use before you implement a plan and before you open a pull request.
---

# Review a plan or a diff

Three agents review the work in parallel. Each agent sets `model: opus` in its own file, so the review runs on Opus when your session runs another model. `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` is the exception (see step 2).

## 1. Find what to review

- A plan: the text that the user gave you, or the plan file.
- A diff: the change since `main`. The fixed point is `git diff --merge-base main`. Use `git log main..HEAD --oneline` for the commits.

Before you review a diff, run `git fetch` and check that local `main` is not behind `origin/main`. If it is behind, tell the user, because the diff then holds commits that are already merged. The reviewers also read untracked files, because `git diff` does not show them.

Find the issue number from the branch name, the pull request body or a `Closes #N` line. If you cannot find one, ask the user. With no issue or spec, the spec reviewer says so and stops.

## 2. Start the three agents in one message

Start these agents in parallel, in a single message:

- `msnow:standards-reviewer`: does the change follow the written rules of the repo?
- `msnow:spec-reviewer`: does the change do what its issue asks, and nothing more?
- `msnow:correctness-reviewer`: does the change work, and what can it break?

Give each agent the plan, or the way to get the diff, and the issue number. Do not give it your own conclusions. Tell it not to edit files.

- Do not pass `model` when you start these agents. The agent file sets `model: opus`, and a `model` parameter on the call overrides it.
- Do not use `subagent_type: "fork"`. A fork inherits this conversation and runs on the model of the session.
- `CLAUDE_CODE_SUBAGENT_MODEL` does not override `model: opus` in an agent file. `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` does, and the agents then do not run on Opus. Tested on Claude Code 2.1.358.

## 3. Keep the three reports separate

Do not merge the reports. Do not rank findings across reports.

Each finding has one severity:

- `major`: can cause unauthorized access, data loss or deletion, or exposed secrets. The `CONTRIBUTING.md` of the repo can add more majors.
- `minor`: a real problem that is not major.
- `nit`: a wording or style problem.

## 4. Run one round

1. Fix each finding, or answer it with the reason that you did not fix it.
2. Run a second round only when the first round found a major.
3. A major that you did not fix stays open, even when you give a reason. When a major stays open, stop and ask the user.
4. When a fix would change a plan that the user approved, stop and ask the user.
5. For a plan, start to implement only after the user decides. For a diff, read the Agent limits of `CONTRIBUTING.md`.
   - If the limits let an agent open a pull request without asking, ask the user in two cases only. These are a major that stays open (item 3) and a fix that would change an approved plan (item 4). In each other case, open the pull request. If one is open already, push to it.
   - If the repo has no such limits, open the pull request only after the user decides.

## 5. Write the result under Evidence

Put this under Evidence in the pull request:

- For each reviewer: the number of findings, and what you fixed.
- Each finding that you did not fix, with its severity and your reason.
- Under each major that stays open: the decision of the user.
- Whether a second round ran.
