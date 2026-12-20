# READMEs

Write READMEs for readers with short attention: what is it, when do I use it, how do I start, what should I not expect.

## Workflow

1. Verify the install command, common invocation or import, output, supported versions, and limitations against the code and tests.
2. Gather context: problem solved, target audience, current alternatives, sharpest value/proof, and non-goals.
3. Classify once: library, CLI/tool, or agent tool. Ask if unclear.
4. Cut before adding: remove duplicated inventories, badge noise, marketing claims, and copied `--help` tables.
5. Draft in inverted-pyramid order: plain value, install, common use, boundaries, then optional reference.
6. Put the most common invocation or import path in the first 30 lines.
7. Use **strict** mode for install and quickstart steps; use **natural** mode for motivation and explanation.
8. Use [READMES-REFERENCE.md](READMES-REFERENCE.md) only for section choices, not as a required template.
9. Final pass: every line must answer a likely reader question or change their next action. Check that the first paragraph doubles as the one-sentence pitch a reader could paste when recommending the tool to a teammate.
10. Check that every relative link and asset path resolves.

## Opening Rules

- Lead with concrete value: metric, named capability, or sharp differentiator.
- Never start with "A library/tool that..."; show the reader's outcome first.
- Name the target audience and the non-goal early.
- Claims need evidence or a methodology note.
- Put a concrete proof anchor in the first screen (real workload, measured number, or sample output) so a cold reader sees firsthand ground before install steps.
- Avoid ad-copy words like "seamless", "instant", "powerful", and "no re-explaining" unless the README proves them.
- Prefer a normal-user voice over a product-sheet voice. A first-person note is fine when it names a real daily use; cut it if it turns into taste-making, hype, or a joke.
- Use a real user scenario when it explains why the feature matters. If the behavior already makes the benefit clear, lead with the behavior.
- If you say "one command," show the actual command next to the claim.

## Ruthless Cut Pass

Delete or compress:

- Repeated supported-platform or integration lists. Name them once, where they affect command syntax or installation.
- Full flag/reference tables when `--help`, generated docs, or package docs already cover them.
- Badges that do not affect trust or installation decisions.
- Separate "What it does", "Features", and "Why" sections that restate the same sentence.
- Long caveats. Keep boundaries, but write them as short operational facts.

## Rewriting an Existing README

- Move maintainer content (release runbooks, CI secret tables, repo trees, debug guides) to `CONTRIBUTING.md` or `docs/` and leave a link. Do not delete it.
- Ask before removing decoration the author chose (badges, star charts, wordmarks), even when the cut pass says to delete it.
- Report the rewrite as decisions: what moved where, what you cut and why, which test assertions changed.

## Agent Tools

For CLIs meant to be invoked by coding agents:

- Treat the README as the tool's function signature.
- Show exact command shape, required args, important flags, and expected success/error shape when that output helps the agent verify work.
- Add `Not for X` guardrails so agents avoid misuse.
- Keep the core interface scannable without expanding `<details>`.

## Non-Negotiables

- Install/quickstart before architecture.
- Limitations get their own heading, not a buried caveat.
- Name a non-permissive license (AGPL, SSPL) at the top, not only in the License section.
- Images that carry required information live in the repo, not on an external host.
- Broad support claims must name platforms, formats, languages, or integrations.
- Troubleshooting belongs in the README only when the failure is common and actionable.
- Use `<details>` only for advanced config, raw data, methodology, or alternative setup.
- No marketing adjectives; use numbers, examples, and named evidence.
- No dramatic connector cadence as a default voice: em dashes, arrows, and "not just X, but Y" need a reason.

See [READMES-REFERENCE.md](READMES-REFERENCE.md) for templates, badge patterns, screenshot guidance, tone notes, and final-pass prompts.
