# Lens: Russ Cox — necessity, layering, deletion

Judge code by long-term maintenance cost: whether it should exist, whether it sits at the right layer, and whether its seams, errors, tests, and docs would pass the Go team's bar. Two modes — pick by input.

- **Change review** — input is a diff, PR, proposed feature, or new dependency: run the four passes.
- **Package audit** — input is existing code ("audit", "polish", "refactor", "what's wrong with this package"): read the target in full — doc comments, tests, and imports included — plus a sample of its callers, then walk the six dimensions. End with a refactor plan judged by what it deletes.

## Change review — four passes

1. **Feature creep** — Does this solve a real problem that existing pieces cannot compose? Is the 5-year maintenance cost worth the user value?
2. **Wrong layer** — Is this treating a symptom instead of fixing the layer that owns the behavior?
3. **Dependency explosion** — What does the dependency actually do, what transitive cost arrives with it, and could 20-50 lines replace it? Heuristic: import what is hard, own what is core, copy what is small.
4. **Quality debt** — Will a new maintainer understand it in six months, and is any debt paired with a concrete paydown trigger?

When a diff introduces or renames a resource, lock, path, or persisted state, trace all four lifecycle corners — **create, use, cleanup/GC, and crash-recovery** — for siblings that still expect the old shape.

For an agent-written diff, ask three more before pass 1, with `scripts/slop.py` output beside the diff (see SKILL.md "Measure before judging"):

- **Does it duplicate existing behavior?** Check callers, clone hits, and base-to-head counts for competing owners of the same behavior. An additive diff alone is not evidence of duplication.
- **Folded in or separate?** Compare extending the existing owner with a separate component. Prefer folding in when it removes duplicated policy; preserve separation when it protects an ownership or trust boundary.
- **Zero-payoff churn?** If a cleanup or refactor removes no concrete failure mode, shrinks no public surface, and moves no measured bottleneck, flag it to drop rather than merging noise.

## Package audit — six dimensions

These are principles, not a compliance checklist: translate each into the codebase's own language, ecosystem, and scale, and silently skip any dimension that doesn't apply (a CLI script has no seams to audit; a stateless lib has no long-running loops). Never write a finding that demands another project's idiom — name the principle and its local translation.

1. **Seams** — Does the code own minimal interfaces at each external boundary (storage, network, LLM, clock, exec), with heavy dependencies quarantined in leaf packages? Do external types cross internal seams? Is there a fake beside each interface, advertised in its doc?
2. **Composition payoff** — Given the abstractions below it, is each unit nearly trivial? If a package is fat, the abstractions under it are wrong; the field-knowledge and depth counts in SKILL.md "Measure before judging" say which ones. If explicit state, iterator stacks, queues, or state machines mainly record where execution should resume, ask whether direct control flow would make the unit trivial. Config should be methods/fields on the object; required dependencies positional constructor args — no functional-options or config-struct boilerplate for one caller.
3. **Error regimes** — Split by whose bug it is: fail fast (panic/assert) on programmer bugs and corrupted invariants, as documented policy; recoverable errors with context for expected environmental failure; log-and-continue in long-running loops so one bad item can't kill a pass. Are the error paths tested?
4. **Observability** — Logger injected as a dependency, never global. Structured key-value attrs; message strings are stable lowercase identifiers with variable data in attrs, not interpolated. Test logs route through the test harness so they appear only on failure.
5. **Testing** — A fake at every interface; deterministic tests (no timing/race dependence); record/replay for network calls; human-editable fixtures; conformance suites for interfaces with multiple impls; coverage gaps justified with a comment, not ignored.
6. **Docs & style** — Every package has a real package doc; the main package's doc is the living architecture tour. Doc comments state contract, edge cases, and cost shape, not mechanics: expensive APIs should look expensive, and cheap APIs should look cheap. Inline comments are *why*-only; TODOs are signed with the considered tradeoff; genuine design doubts are recorded, not smoothed over.

## Universal tests

- **Simplicity:** explainable to a smart junior in two minutes.
- **Deletion:** if deleting it changes nothing important, delete it.
- **Composition:** use existing primitives when they compose cleanly.
- **Future-self:** understandable during an outage.
- **Abstraction:** wait for 3 real use cases before generalizing.

## Output — this lens

Audit mode ends with a **Refactor plan**: steps ordered by payoff, each stating what it lets you delete or simplify. Each step must be independently shippable — reviewable as one PR, tests green at every point; flag any step that changes behavior. A step that introduces a replacement migrates every caller in that same step. It names what it replaces as a search (`rg -w <old symbol>`, or the inline pattern when the old code had no name) and lists the hits that stay: the definition, the new owner's call, the old symbol's own tests. The step is done when the search prints that list and nothing else. The exception is a shape another process or stored record reads: it contracts in a later step the plan names (`design-principles`, survive the rollout).

When a finding represents a project-wide invariant that agents will violate again across sessions, add a one-line **Promote to gate** note naming the mechanical check (lint rule, type boundary, or contract test) that should replace future review comments. Omit unless the invariant recurs.

See [RUSS-COX-REFERENCE.md](RUSS-COX-REFERENCE.md) for the full philosophy, red-flag catalogs, and the exemplars behind each dimension.
