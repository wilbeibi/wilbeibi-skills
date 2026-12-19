---
name: interrogate
description: Sends independent adversaries to break a change or design and reports only the failures a rerun confirms. Use for "interrogate", "adversarial review", "multi-model review", "challenge this", "stress test this code", "find blind spots", or "tear this apart". Do NOT use for a lens-based diff review (use code-review) or systems-design trigger checks before code exists (use design-principles).
disable-model-invocation: true
---

# interrogate

Adversaries try to break a change or a design. A finding survives only when the parent reruns its command and sees the failure. Report the findings. Do not apply fixes.

**Roles.** The *parent* is the agent running this skill: it frames, launches, verifies, and reports. An *adversary* is a fresh subagent that sees only the brief below and works in its own worktree. Use the platform's equivalent capabilities while keeping these boundaries.

## 1. Frame

The scope is what the user names. Otherwise it is the branch diff from its merge base with the base branch, through the working tree, including uncommitted and untracked files. Restate the intent in one to three sentences: what the change must do and what it must keep working, from the user's message, the commits, and the PR description. Ask the user when the intent is unclear.

Done when the scope names a base revision and the intent is written down.

## 2. Snapshot

Take one snapshot of the scope so every adversary sees the same tree and the user's index and working tree stay untouched. Untracked files are included; ignored files are not.

```bash
idx=$(mktemp); cp "$(git rev-parse --git-path index)" "$idx"
GIT_INDEX_FILE=$idx git add -A
snap=$(git commit-tree "$(GIT_INDEX_FILE=$idx git write-tree)" -p HEAD -m interrogate-snapshot); rm "$idx"
git worktree add --detach "$(dirname "$(git rev-parse --show-toplevel)")/interrogate-<slug>/adv-<n>" "$snap"   # once per adversary
```

Put the worktrees beside the checkout, not in a temp directory, so configuration that build tools read from parent directories (`.cargo/config.toml`, direnv, `.npmrc`) applies to them as it does to the checkout.

Ignored setup such as `node_modules` or `.venv` is absent from the worktrees; tell each adversary how to install or point at it. For a design or plan with no code yet, the worktrees hold the current tree for probes and prototypes. Outside a git repository, give each adversary its own copy under the temp directory.

## 3. Fan out

Launch three adversaries in parallel, in the background where supported. Use the models the user names; otherwise prefer different model families when the platform lets you choose, and fresh contexts of the same model when it does not. Give each one the scope, the base revision, the intent, its worktree path, any setup notes, and this brief verbatim:

> Break this change. Prove each finding with a run against the real code, such as a failing test, a repro script, or command output that shows the wrong behavior. For a design or plan, run a prototype or probe the current tree. Work only in your worktree; add repro files there, and do not edit tracked files, the original checkout, live services, or shared state. Report each finding with a title, the exact command, the output it printed, and the output the intent requires. Leave out anything you did not run. That covers style, naming, structure, and risks that need a future change to matter. No findings is a valid result.

If an adversary returns nothing, continue without it and record the dropout. Keep at least two. Without subagents, run one adversary pass yourself after framing and report that the review was not independent.

## 4. Verify

For each worktree, run `git status --porcelain --untracked-files=no` first. Any modified tracked file means the adversary may have proven a failure in code it changed: rerun its findings in a fresh worktree from the same snapshot, or drop them.

Then rerun each finding's command. Keep it when the output shows the failure and the failure breaks the intent. Drop it when it does not reproduce, the output does not show the failure, the behavior matches the intent, or it needs a future change to matter. Merge findings that share a root cause and credit every adversary that found it. Keep every verified finding; do not pick one adversary's list.

Done when every reported finding is kept or dropped with a reason.

## 5. Clean up

Remove the worktrees with `git worktree remove --force <path>` unless the user wants the repros kept; list any paths kept.

## Output

- **Intent**: the restatement.
- **Findings**: for each verified finding, the command, its output, how it breaks the intent, and the adversaries that found it. Say "no verified findings" when none survive.
- **Dropped**: for each adversary, the count of dropped findings and why.
- **Coverage**: the adversaries that ran and their models, any dropouts, and whether the review was independent.

When verified findings survive, offer the next step without auto-running: fix and lock in the repro as a regression (`test-writing`), or draft the PR/review comment (`write-docs`).

Adapted from [pstack/interrogate](https://github.com/cursor/plugins/blob/ab1f702ce8e8b6557edb56b09f52cde8bfb83f17/pstack/skills/interrogate/SKILL.md), with steps inlined from [pstack/arena](https://github.com/cursor/plugins/blob/ab1f702ce8e8b6557edb56b09f52cde8bfb83f17/pstack/skills/arena/SKILL.md), under the [MIT license](LICENSE.pstack).
