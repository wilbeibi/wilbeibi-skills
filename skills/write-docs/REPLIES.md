# PR Replies and GitHub Comments

Write for a busy colleague who needs to decide their next action in 30 seconds. Use **natural** mode: peer-to-peer plain English, never an audit report, paper, or terse command.

Read the PR description, linked plan, and full thread at the current head before drafting. Never post a reply or comment that repeats what the author already wrote.

## Replying to reviewers on your own PR

- **Warm, full sentences.** Start a multi-point response with brief thanks; credit real catches ("Good catch"). A bare "Done" or clipped fragment reads as rude.
- **Answer only the reviewer's points.** Do not restate the PR description or design doc. For multi-point reviews, give each bullet a clear status (`Fixed in <sha>`, `Not changed — <1-line reason>`, `Deferred to #N`) and a short tally.
- **Lead with intent and deletions.** Explain what the fix achieves rather than listing edited files or env flags. If the fix removed code or a mechanism, state how many lines or guards disappeared.
- **Put direction changes in sentence one.** When fixing a finding leads you to propose deleting a feature or changing approach, state the conclusion first, share the real path that got you there, and hand the decision back:
  > I went to fix your point read and ended up wanting to delete the whole exit. [2–3 short blocks with evidence.] Your call. I'll hold the push either way.
- **Soften mid-review adjustments.** Frame an extra change gently ("One adjustment in this revision: ...").
- **Keep handbacks to one sentence.** When re-requesting review after fixes, state the head SHA and what changed in one line.
- **Ping with restraint.** `@`-mention a reviewer on a top-level reply only when they must come back and act, never for FYI or CI updates. Before closing a superseded PR, thank reviewers who spent time on it.

## Commenting on a colleague's PR, plan, or issue

Write for two readers at once: the **PR author** (a human skimming in 15 seconds) and **their agent** (reading the diff and deciding what to edit).

- **Default to restraint.** Bare approval beats a ceremonial summary on a clean change. Read the PR body, linked plan, and open threads first so you never re-raise an acknowledged tradeoff. Pick only the top 1–3 highest-ROI points, and put each point where it can be acted on (later-PR issues wait for that PR; design questions on an impl PR go to the plan as questions).
- **Inverted pyramid: conclusion + evidence → problem core → key details.**
  1. *Lead (1–2 sentences):* state what breaks or which design is better, whether it is proven (repro, test, prod measurement) or read from code, and the action stance (fix before merge, check to settle uncertainty, or non-blocking suggestion).
  2. *Problem core:* name the broken invariant or concrete failure — or, for a design alternative, the constraint/tradeoff that forces the choice and the cost of your suggestion.
  3. *Key details:* anchor to exact symbols or reviewed-SHA permalinks (`?plain=1` for Markdown) and give the minimal failing input or sequence. Put long repro tests or tables in `<details>`, never an inline wall of text.
- **Cut what the author and their agent already know.** Never summarize the PR back to the author or list mechanical diff stats (`+151/-25`).
- **Never leak internal review rounds.** Do not narrate your investigation passes, trigger sweeps, ruled-out checks, or draft revisions — the reader only cares about what survives on their PR.
- **Concrete over vague, peer tone over managerial.** Replace vague hedges (`may cause issues`, `could be fragile`, `some edge cases`, `a bit complex`, `worth considering`) with exact inputs and consequences, and bold key leads so a human can skim. Ask instead of commanding (`How about ...`, `Can we ...` — not `Please ...`, `Ask:`, `What I need from you`). Cut self-defense (`so nothing waits on me`), credit-claiming, and blame words.
- **Claim what you checked, and say where your view ends.** Write findings as what you read or found (`I found no missing-layer errors in prod runner logs`), not as facts about the system (`no runner logged a missing layer`). Keep an inference visibly an inference (`the pool dropped about 100 TiB around the applies`, not `the applies freed 100 TiB`). Name what you could not see (`I had no access to runner-60, so I may be missing context you have`) and put open points as questions the author's own notes or agent can answer, not verdicts. This is scope, not a hedge: one plain sentence, no stacked `may`/`might`.
- **Gloss references and edit in place.** Any issue/PR number or internal shorthand (`G3`, `#2832`) gets a parenthesized phrase on first mention. Keep cross-PR heads-ups to 1–2 sentences. For a small follow-up on a thread where you already commented, edit your existing comment with a dated `Update:` line instead of piling on.

## Cut AI tells before posting

- Drop filler praise (`thorough`, `overall looks great`), stacked hedges (`looks like`, `would need to`), self-blame (`that's on me`), and over-complete robotic sentences.
- Scope single-host or local benchmarks conservatively: past tense, request size, where measured, and note that fleet numbers will differ.
- Do not cite local scratch paths (`/tmp/...`, `/Users/...`), and do not commit the user to extra work (`happy to share if useful`, not `happy to open a PR`).

## Check before posting

```bash
python3 scripts/prose_lint.py --mode natural --artifact reply <comment.md>
```

Self-trim before handing the draft for approval: at most 120 words outside `<details>` (`reply-length` flags more; go over only when a multi-point review needs it), a first sentence that a reader new to the thread can follow, and every lint error fixed. Cut any sentence that leaks review process or does not change the author's next action. Fold long repros into `<details>`. For substantial or contested comments, have a fresh subagent with no review context check what the author would take away and what would irritate them.
