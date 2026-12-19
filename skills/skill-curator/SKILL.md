---
name: skill-curator
description: Audit a skill library for duplicated guidance, contradictions, bloat, dead references, defects, and usage-trace ROI. Use when cleaning, consolidating, or de-duplicating a skills tree, or reviewing skill usage traces and session history to suggest improvements.
disable-model-invocation: true
---

# skill-curator

## Workflow

1. **Inventory** — `for d in <root>/*/*/; do grep -E '^(name|description):' "$d/SKILL.md"; done`
2. **Cluster** — group by topic; flag pairs whose descriptions overlap or triggers could both fire.
3. **Read suspects** — never classify from description or regex alone.
4. **Classify** against taxonomy below.
5. **Surface findings + recommended fix** — get direction before multi-file refactor; small isolated fixes can proceed.
6. **Fix and verify**. Don't commit unless asked.

## Taxonomy

- **Forked script** — same script copied across skills. Diff for drift. One owner; the other points to it.
- **Contradiction** — conflicting instructions for the same artifact. Pick owner; other defers.
- **Restatement** — one skill re-derives another's content. Replace with a one-line pointer.
- **Bloat** — frequently-loaded file carrying rare detail. Externalize to `references/`; keep quick-fixes inline.
- **Unused or over budget** — a skill no session log has read, or descriptions that together exceed the harness's list budget (Codex: 2% of context, then equal truncation). [steipete/agent-scripts skill-cleaner](https://github.com/steipete/agent-scripts/blob/main/skills/skill-cleaner/SKILL.md) measures both for Codex; elsewhere, sum description bytes by hand.
- **Internal defect** — duplicate headers/numbering, dead path refs, dead code.
- **No graceful degradation** — hard failure with no fallback when a tool is missing.
- **Wish** — a line that fails either test: deleting it changes nothing the agent does, or nobody can tell from the output whether it was followed. Delete it, or rewrite it as an observable trigger, an action, and an artifact or exit code. Numbers and citations do not cure a wish: a score gets gamed, and a source helps the author recheck, not the agent comply. In this repo, `scripts/skill_usage.py` reports which skills are reachable, loaded, and leave their artifact.
- **Smell** — a single skill that fails on its own. From a 238-skill survey (arXiv 2607.01456), the ones worth flagging: stepless workflow; option buffet (choices with no decision rule); rationalization loophole ("usually", "if needed"); buried gotchas (traps mid-paragraph instead of in Notes); confusing description (what, when, and keywords blurred into one sentence); time-sensitive claims; non-third-person description; XML or backslash paths in frontmatter.

## Usage-driven review

When asked to review skill usage traces or suggest skill-library improvements from recent sessions:

1. **Measure usage with denominators.** Run `scripts/skill_usage.py` (and `scripts/skill_usage.py <name>` for a target skill such as `wilbeibi-mode`, plus `agent-check/scripts/audit` if present). Check link age and reach before judging: never flag a 0-cost `catalog` skill or a skill linked <14 days ago as unused bloat; focus on `auto` skills with zero/near-zero loads over 30d+, low `artifact` rates, and high `missed` counts.
2. **Read real human prompts, not just load counts.** Sample recent user prompts and mid-session corrections/pivots (excluding tool results, hook injections, and subagent hand-backs) to find: (a) manual multi-skill transitions that merit a 1-line conditional nudge, (b) split skills bypassed in favor of a sibling entry point, and (c) high-leak prose skills (`missed` or low `artifact`) that should move up the Poteto pyramid into deterministic scripts, lints, or hooks.
3. **Read every suspect before classifying.** Never propose demoting, merging, or deleting a skill from its description or load count alone.
4. **Rank recommendations by reversibility.** Present findings read-only first: (1) `auto` → `explicit`/`catalog` demotions that cut per-turn description bytes, (2) high-evidence conditional nudges, (3) prose-to-script/hook promotions, (4) genuine overlaps/merges. Wait for confirmation before editing.

## Rules

- Read every claimed defect before asserting it — heuristics misfire on code blocks and intentional parallel structures.
- One owner per capability; the other references it by explicit path.
- Progressive disclosure: description → SKILL.md (terse) → `references/REFERENCE.md` (deep). Terseness scales with load frequency.
- Fix the defect only — no adjacent refactoring, no extra cross-links.

## See also

- `write-skill` — author one new skill.
