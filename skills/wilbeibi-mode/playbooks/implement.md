# Implement

1. Identify the acceptance check, target branch and any agreed line budget. Keep a review-size target separate from a net production limit.
2. Make the change. Read [test-writing](../../test-writing/SKILL.md) when adding or changing tests.
3. Before handing off, use [code-review](../../code-review/SKILL.md) (Russ Cox) on your own diff. Follow the project's measurement rule. Check the largest increases for existing code to reuse, misplaced logic and superseded paths to delete. Treat local hook hints as leads.
4. After edits, rerun affected checks and remeasure the final diff. If still over budget, explain what would break with further cuts and ask before raising it.

Report the measured delta, any agreed limit and what you verified.
