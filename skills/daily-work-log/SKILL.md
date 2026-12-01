---
name: daily-work-log
description: Reconstructs a person's workday across agent sessions, commits, and reviews, including what still needs follow-up. Use when asked for a daily work log, “我今天推进了什么”, or “我昨天的 work 还有什么要收尾”.
---

# Daily work log

Open with the local date and the most consequential outcome. Group the rest by the work the person advanced.

1. **Find the day's work.** With `catchup`, list both session histories across directories:

   ```sh
   catchup claude --all-dirs --list
   catchup codex --all-dirs --list
   ```

   Increase the listing limit if it ends inside the requested day. Read the relevant exchanges by ID,
   for example `catchup claude --id "$session_id" -q "$topic"`.
   Use the timestamps of the actual exchanges to decide what belongs. A resumed chat can span several days.
   Without `catchup`, use the available session history or supplied excerpts and name any gap.

2. **Establish the outcome.** Keep decisions, investigations, and local work even when they produced no commit.
   Distinguish the user's decisions, work done on their behalf, and teammates' updates.
   Combine mentions of the same change across agents and worktrees.
   Check claims of completion against the relevant diff, merge, review, or journal entry.

3. **Hand back the open ends.** For each workstream, give the outcome, a source, and who moves next if anything remains.
   Read a todo's completion condition before calling it done. For example, submitting a review leaves
   “revisit after the author replies” open until the reply and follow-up decision.
   Date later developments separately when recapping an earlier day.

Return the log in chat. When asked to save it, read the target day's entry and append only new facts
through the journal's existing capture workflow. Use `obsidian-capture` for an Obsidian journal.
