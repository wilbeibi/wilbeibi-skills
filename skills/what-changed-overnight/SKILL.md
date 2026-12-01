---
name: what-changed-overnight
description: Summarizes what changed upstream in a repository over a time window or between two revisions. Use when asked “what changed overnight?”, “昨晚 upstream 变了啥”, or “what came in since my last pull?”.
---

# What changed overnight?

Name the repository, target branch, and comparison range on the first line.
Resolve the requested branch or the default branch on the upstream remote. For a past window, use the
recorded cutoff revision as the endpoint and keep every activity claim inside that window.

| What the user asked | Evidence to use |
|---|---|
| What landed overnight? | State the start, cutoff, and local time zone. If the user gave no start, use the previous local evening and state the hour chosen. Use timestamped merge or push events on the target branch, or recorded branch tips bracketing the window. |
| What came in since my last pull, or between two SHAs? | Compare the actual old and new tips. For a past pull, recover its tips from the update record or reflog. An explicit pair of revisions defines its own range. |

Commit author and committer dates can predate arrival on a branch. If the arrival evidence or old tip is missing,
say which comparison you could verify. A dated commit list alone cannot establish what landed overnight.
Two observed tips establish the net change. Claims about intervening pushes require event history.
Inspect the remote through the host or a fetch. Keep the current branch and working files in place.

Group related changes by effect. Read the diff or discussion behind each item. Link the commit, the file
at that revision, or the discussion itself. For a local-only remote, cite `git show <sha> -- <path>`.
Explain what changed for a caller or for work the user has in flight. If a review or decision
matters to that work, identify its stage and target branch. Distinguish a proposal, a merge, and a release.
Use a small dependency diagram when one change makes another possible.

A verified empty range gets one line. If a source was unavailable or incomplete, name the gap.
