# Commits and PRs

A commit message is not a label for the diff — the diff already says what changed. It exists to answer the question a maintainer will have in two years: *why does this code look like this?* Write for the reader running `git log` during an outage.

Read the complete diff and verification output before drafting. Use **natural** mode: clarity and consistent terminology matter, but a mechanical procedural voice does not.

## Subject line

`affected/package: short lowercase summary`

- Name the package, module, or subsystem the change lands in, then a colon.
- Lowercase after the colon; no trailing period; imperative mood (`fix`, `add`, `drop` — not `fixed`, `adds`).
- Under ~70 characters. If it won't fit, the change is probably two commits.
- Scope by what the change *affects*, not where the file happens to live.

## Issue titles

Follow the subject-line prefix, as Go and Tailscale do: `affected/package: one clause`.

- Prefix with the real package path (`runner/volumes:`, `wgengine/magicsock:`); join several with commas (`portlist, util/linuxfw:`).
- One clause. Put numbers, causes, and "so ..." consequences in the body.
- A bug names the symptom and, when one exists, the identifier: `net/http: Server.Shutdown closes new connections without answering their first request`, `runner/volumes: attachVolumes attaches disk volumes serially`.
- A change or idea uses the imperative: `net/netcheck: don't stick to home derp if it's removed from DERP map`.
- An umbrella or tracking issue names the topic: `volumes: disk volume performance (start, read, commit)`.
- When you edit one of your own issues whose title breaks these rules, retitle it in the same pass.

## Body: problem → approach → consequences

1. **Problem** — what was wrong or missing, stated so it's understandable without the diff. If a reader can't tell why anyone would want this, nothing else in the message matters.
2. **Approach** — what you did and, when a reasonable person would have done something else, why not that.
3. **Consequences** — what changes for callers: behavior, performance, API surface, migration burden. Include what got worse, with the change as its subject: “this drops X”, not “X is no longer supported”.

## Evidence, not adjectives

Replace every claim of quality with the thing that would prove it.

| Don't write | Write |
|---|---|
| "significantly faster" | the benchmark, before and after, with units |
| "fixes a bug" | the failing input and the wrong output it produced |
| "cleaner" / "more robust" | the count that dropped — call sites, branches, lines, dependencies |
| "should be safe" | the test that covers it, or an explicit statement that it isn't covered |

Paste real output. A pasted `before:`/`after:` block is worth more than any sentence about improvement.

## Rules

- **Deletion is a headline.** If the change removes code, a dependency, or a concept, lead with that — it's the most valuable thing in the message.
- **Deviations get bullets.** If the implementation diverged from an agreed design or a review comment, list each divergence explicitly. Never let a reviewer discover it in the diff.
- **Hedge honestly.** Uncertainty stated with a planned follow-up ("this doesn't handle X; issue #123") reads as competence. Uncertainty hidden reads as a bug.
- **Link the issue,** and say what the link contains so the reader can decide whether to open it.
- **Write for non-native readers.** Reviewers and translation tools read this text. Give each word one meaning, and use the plain verb instead of an idiom or phrasal verb (`start`, not `spin up`). Keep sentences under 25 words.
- **Read fresh — no iteration history.** Write as if the final design was built from the start. Do not narrate local revisions ("v1 did X, round 2 changed to Y") or cite local scratch paths (`/tmp/...`, `/Users/...`). Mention a rejected alternative only when a fresh reader would naturally ask "why not X?".
- **Gloss every reference on first mention.** Never drop a bare `#123` or internal shorthand (`G3`) without a few words naming what it is ("build retention (#1529)", "#2832 (eviction unlink race)").
- **Never hard-wrap at 80 columns.** Put one paragraph or bullet per line so GitHub reflows across screens.
- **No mechanical summaries.** "Updates 12 files" and "refactors the handler" tell the reader nothing they can't get from `--stat`. Reviewers and their agents can read the diff; omit file-by-file `"Changes"` lists and lead with decisions instead.

## PR descriptions

Draft the explanation before filling in the PR template. Write for a teammate who just joined the discussion. Reuse the example that helped them understand the problem. For a fix, trace one failure. Explain why it can happen, what users should be able to rely on, and why the fix is worth its cost.

| Implementation summary | Explanation |
|---|---|
| Skip the cache on the last retry. | A corrupt cache entry can hide a readable file. A retry can reach another server with its own bad copy. We keep fast cache hits on earlier attempts. On the last attempt, we accept a slower read to fetch the original directly. |

Put the most important information first and save the details for later. A reader who stops after any layer should still have what matters most.

1. **Title** — the outcome, in the subject-line format above.
2. **Lead** — what the reviewer needs to act, without scrolling.
3. **View** — a visual aid when it answers a question faster than prose.
4. **Details** — evidence and review aids, in the order the reviewer needs them.
5. **Links** — everything else.

### Lead

Write these four first, a line or two each:

1. **Context** — the situation, and why it matters now.
2. **Problem** — what is broken, missing, or at risk, in one or two sentences.
3. **Outcome** — what is true after merge. Describe the result, not the diff.
4. **Ask** — what you need from the reader: a review of a named part, a decision between named options, an action, or nothing (FYI only).

Take the why and the ask from the user, the session, or the linked issue. If none of them states it, ask the user. Do not invent a plausible motivation or a generic "please review".

If the lead does not fit in about five lines, stop and tell the user. The change probably needs a conversation or a split before it needs more text.

### View

Choose the form by the question a reviewer still has. Skip visuals when a sentence is enough.

- **How does this happen?** Trace one case through a sequence or state diagram. Mark where the outcome changes.
- **Why choose this approach?** State what the design protects. If several options are plausible, compare them in a table using the same scenarios for each.
- **How do we know it works?** Show the observed results before and after the change for the same input.

A diagram and a table can coexist when they answer different questions. GitHub renders Mermaid in PR descriptions. Use ASCII for plain-text commit messages.

### Details

Give the details in this order. Expand the problem only if the lead was not enough.

1. **Approach and consequences** — high-value design decisions and tradeoffs, with evidence. Keep routine implementation details in the diff or the linked plan.
2. **How to review it** — a compact commit table or the order to read files in, separating core logic from mechanical fallout.
3. **How it was verified** — headline numbers and honest caveats upfront; fold long test output, repro commands, and review-finding logs into `<details>` blocks.
4. **What's deliberately out of scope,** so nobody reviews for something you chose not to do.

### Metadata hygiene

- If scope grows from a bug fix to new settings or behavior, retitle (`fix` → `feat`) and remove stale auto-labels.
- Keep at most one head-pin line (for example, `Re-reviewed at`), always equal to the current PR head. Fold older rounds into the findings log.

### Check before posting

Run `python3 scripts/prose_lint.py --mode natural --artifact pr <body.md>` and fix any errors (leaked local paths, hard-wrapped paragraphs, duplicate head-pin lines).

### Links

Link the issue, design doc, or longer write-up last, for readers who want to dig in. Do not make it the message.

If the PR is one commit, do not paraphrase the commit message. Put the lead on top and the commit message below it as the details.

## Self-check

Hide the diff. Can a reviewer explain why the old behavior fell short, why the change works, and what it costs? If there's a plausible alternative, can they say when they'd prefer it? If they can only repeat what changed, rewrite the explanation.

For a PR, then read only the lead. Does the reviewer know why this matters now, what is true after merge, and what you need from them?
