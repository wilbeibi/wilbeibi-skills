# Complexity gate — deciding a contested call

Read this only when you're genuinely unsure whether a change is worth its complexity. The gate in [COMPLEXITY.md](COMPLEXITY.md) handles the clear cases; this is for the border.

## Why the gate exists at all

Changing existing code has two paths. Folding a new case into an existing abstraction means understanding the surrounding code; adding a branch or pasting a block beside it doesn't. So the cheap path is always additive — and an agent on defaults takes it every time, so complexity only grows. (GitClear's analyses of large AI-assisted codebases report a shift away from moved and refactored lines toward pasted and duplicated ones. Its line-level method can't separate real duplication from legitimate boilerplate, so read it as a direction, not a measurement.) The gate exists to push your own edits back toward folding in.

SlopCodeBench measured the same effect rather than inferring it. Its two metrics — verbosity, the share of lines that are clones or slop-rule hits, and erosion, the share of function mass (complexity × √lines) sitting in functions over complexity 10 — put established repos at roughly 0.15 and 0.31 and agent output at roughly 0.33 and 0.68, about double on both. The benchmark's structure is the more important finding: it feeds specifications in rounds and erases the agent's context between them, mimicking real use, and under the strict criterion (every checkpoint's tests pass) every model tested scored 0%. Bad decisions compound because nothing remembers them. The reviewer is in the same position — it sees one diff with no memory of the last — which is why the gate asks for the landing zone's measured state and not just the change's shape. The same source warns that an LLM asked to rate code quality is close to a random number generator and that pairwise judgments flip when the candidates are renamed; the metrics exist because taste doesn't transfer to the judge, and the article is explicit that the metrics still bottom out in hand-written rules. Use them to locate, not to conclude.

## Why the layer question comes first

Complexity is not a property of a change; it's a property of (change, layer). The same behavior implemented at the wrong layer can cost an order of magnitude more — and the wrong-layer version is almost always the one with the *smaller diff*, because a symptom patch is five lines where the fix in the owning layer is fifty plus a migration. Every heuristic that scores local damage, including all of SKILL.md's after-edit checks, is therefore structurally biased toward the wrong layer. That is why layer is question 1, and why the small-diff warning exists to counterweight the rest of the list.

Wrong layer is also the *cause* of tangling, not merely a sibling of it: when layer N fixes a problem owned by layer N−2, layer N has to encode an assumption about N−2's behavior. That is how "module B depends on A never returning 17" gets written in the first place.

The third attractor named in question 1 — *the layer you already own* — is structural rather than cognitive: fixes land on org boundaries instead of problem boundaries, which is Conway's law applied to bug fixing. Its observable symptom is the same bug fixed N times in N teams' layers, none of them the owning one, so "has this been fixed somewhere else before?" is the cheapest wrong-layer detector available. For an agent the same attractor is the file already in its context.

**Concrete layer-cut exemplars:** `thundersnap` mounts user data and secrets as nested btrfs subvolumes, so a native snapshot of the rootfs excludes them by construction — no exclusion lists. `strands-box` binds its egress listener inside the child's routeless network namespace and passes the fd back via `SCM_RIGHTS` instead of layering veth/iptables. **The over-cut flip side:** `nanvix` cuts Linux itself for fast cold start, then pays by reimplementing POSIX and in IPC overhead on every ordinary syscall — cut only layers that do not serve your actual contract.

## Two kinds of cost — weigh tangling harder

A change adds cost two ways, and they are not equal:

1. **Repetition.** Duplication, near-clones, boilerplate. The program got longer without doing anything new. Easy to see, fixable later.
2. **Tangling.** New coupling between parts that were independent — feature A now silently affects B; module B leans on A's internals; shared mutable state. This compounds: to reason about one thing you must now hold the other in mind too. Add a tangle touching n existing parts and you've opened up to ~n new interactions. Cheap to write, increasingly expensive to understand and change.

Both are flagged in SKILL.md, but when they trade off, tangling is the one that compounds. Spend your budget removing it first.

## Simple is not easy, and not "less code"

Two traps when judging the border:

- **Easy ≠ simple.** Easy is what's near at hand — familiar, local, reachable without understanding the rest. Simple is what isn't braided together. The additive edit is usually easy *and* still complex. Judge the artifact — how the system runs, changes, and debugs months later — not how the edit felt to write. (Hickey, *Simple Made Easy*.)
- **Simple ≠ fewer things.** More small, separate pieces beat a few knotted ones. Don't credit a change for adding less code; credit it for adding less tangle. Tidy folder structure proves nothing — module B can quietly depend on module A "never returning 17."

## Orthogonality — what the gate says yes to

Tangling is a negative frame: it can only say no. The positive version is Pike's — good features "cover the space, like a vector basis covering solution space," orthogonal and interacting predictably. That is what question 2 is really asking. A feature that is a linear combination of existing ones adds zero dimensions; it's a point that was already reachable. Non-orthogonal features charge you twice: users must learn the difference between two nearly-parallel things, and every later feature has to be reasoned about against both — n entangled features leave O(n²) interactions to keep straight where orthogonal ones leave O(n).

Three limits, because the metaphor is not the thing:

- Vector spaces are linear and their dimensions cost the same; real features don't. Orthogonality tells you whether a feature is worth having, not whether you can afford to build it.
- Composition isn't free. A and B together can produce behavior neither has — sometimes that's the whole payoff, sometimes it's an illegal state.
- Maximally orthogonal primitives produce a toolkit the user has to assemble. Products need a convenience layer, which is where this rejoins the layer question: keep the core orthogonal, and let non-orthogonal conveniences live in a layer above it, expressed in the core's terms.

## When a combination is genuinely illegal

The constraint exists whether or not you encode it; you only choose where it lives. Rank the homes by when they fail: **in the type** (compile time, zero checks) > **parsed once at a boundary** into a narrower type (one runtime check, in one place, and the result carries its own proof) > **validated at each use** (N checks that must stay in sync) > **documented** (fails in production, at the user). Move each constraint to the earliest home you can afford. This is Ousterhout's "pull complexity downward" applied to types: the type is the lowest layer a constraint can live in.

The countable version: five booleans admit 2⁵ = 32 states; if six are legal, the type claims 32 and you are hand-defending 26. The scale gets away from you immediately — M bits admit 2^M states, so roughly 34 bytes of state already has more configurations than the observable universe has atoms. That is Armstrong's point in *The Mess We're In*: nobody reasons about a system by enumerating its states, so the only move available is to shrink what the system can represent. Illegal states almost always come from modelling a sum as a product — independent fields multiply, variants add. The mechanical moves: mutually exclusive booleans collapse into one enum; a field that is meaningful only when a flag is set moves inside the variant that enables it; ordering constraints become one type per state, with the operation defined only on the state that permits it.

Two stopping rules. Encode only the constraints a plausible caller would get wrong *and* that are cheap to express — types nobody can read are their own tangle. And on a public API this is a genuine trade: adding a field is compatible, adding a variant breaks exhaustive matches, so you buy safety now with evolution cost later.

**Concrete exemplars:** `celld`'s `Channel` enum is deliberately *not* `#[non_exhaustive]`: adding an egress path breaks compilation until it is wired to the single `output_gate`, and `crates/logic` never branches on `Channel`, so per-channel policy cannot drift. `slatedb-txn-obj` enforces its GC boundary inside the protocol layer rather than trusting every caller to remember the create-if-absent ABA check.

## Reuse is not free — the boundary on "fold in"

Question 4 defaults to folding in, and that default has an edge. Armstrong lists *reuse* among the reasons software got harder, against an earlier world whose advantages included "no reuse of code," "complete control," and being "understandable in its entirety." His accounting is in responsibility, not lines: *I reuse X in program P, I ship P to a customer, the customer reports an error in P, **I am responsible*** — you buy the function and pay in liability, and liability doesn't transfer. So folding in is right where you own both sides and wrong where you don't. Inside a trust boundary it removes duplication; across one it buys that removal with coupling to something you can't change and must still answer for.

Two claims from the same talk are worth carrying alongside it. Complexity is infectious rather than additive — "bad code contaminates good code," which Armstrong rates the single thing to check before taking a job; a bolt-on shim is therefore not inert, and neither is the module it leans against. And entropy falls only when something forces deletion: early Unix discarded unused programs because the disk was small, natural selection by scarcity. Nothing plays that role now — storage, history, and context are all cheap — so deletion pressure has to be supplied deliberately or it doesn't exist.

**AI-era entropy vs deliberate deletion pressure:** agent-heavy repos accrete one-line micro-churn PRs, sprawling roadmaps, and docs that outgrow the code. The counterweight is scheduled deletion: `cocoon` lands explicit `cut:` commits (e.g. `59b34ee`: fold repeated closures, drop derivable state), and `strands-box` runs a `test-critic` that undoes each diff hunk and rejects tests that stay green.

## When to actually add a new abstraction

Question 2 of the gate says compose first. The hard case is when you can't. Add a new flag, type, or layer only when the behavior genuinely can't be expressed by composing what exists **and** the new thing pays off: it has to make many future changes shorter, by more than it costs to carry the abstraction and the interactions it opens. A new abstraction used once is a bad trade. One that absorbs a whole class of cases is a good one.

## The judgment the checks can't make for you

- Two redundant paths that reach the *same* result by different routes are cheaper than two that can *diverge*. The duplication check flags both the same; you decide which is the real risk.
- Whether a constraint is worth encoding in types, or is better left to one parse at the boundary, depends on what the language can say cleanly. Name the principle and its local translation; never write a finding that demands another language's idiom.

## Sources

- Rob Pike, [Simplicity is Complicated](https://go.dev/talks/2015/simplicity-is-complicated.slide), dotGo 2015 — features that "cover the space, like a vector basis covering solution space"; orthogonal features that interact predictably.
- Rich Hickey, *Simple Made Easy* — easy versus simple.
- John Ousterhout, *A Philosophy of Software Design* — pull complexity downward; different layer, different abstraction; pass-through methods as the wrong-layer smell.
- [deslop-please](https://github.com/deterministic-machines/deslop-please) (2026-11), a structural linter for Rust and, since v0.2.0 (`deab9f1`), Go, Python and TS/JS — the source of the "who knows what" counts and of testing a rule against the cheapest move that silences it: its first lints let an allow list fall from 160 entries to 2 through getters, split callers, and merged files, while the redesigned field-leak count stayed at 90. Measured at v0.2.0 on 2026-11-29: on 17 Go infra repos, 3537 field-leak reports were 1205 on protobuf-generated types, 1759 with every site in the type's own package (956 of them only in functions named like `New` or `Open`), and 570 with a site in another package; one rater read 21 reports and judged 4 of 5 Rust leaks and 1 of 5 Go cross-package leaks worth a refactor. It misses sites: a lock taken by Python `with`, and on a Rust fixture a getter leak that stopped being reported once the constructor became a free function. A wording that made the tool's report the first count lost that lock leak in 2 of 3 agent runs, where the hand count alone listed it in 5 of 5. So the skill borrows the tool's definitions and these exclusions and does not call it. An owned counter that searches `.field` by name was tried the same day on 800 of the tool's Go and Rust reports and not shipped: it found 96 to 100% of the tool's direct sites, but on Go cross-package reports it also matched a median of 1.5 files the tool did not list per listed one (75th percentile 6; `Value` matched 200), and 173 of 665 listed sites reach the field through a getter with another name. The extra files mix other types' fields, plain reads, and sites the tool missed, and a name search cannot tell them apart, so the count stays a reading job. The search the Field knowledge bullet names keeps only the files that name the type. Run as written on those 800 reports it found 93% of the direct sites and 81% of the getter sites (searched by the getter's name), with a median of 0.5 unlisted files per listed one on Go cross-package reports (75th percentile 2; files in the type's own directory are left out of this count). On 143 Python and 130 TypeScript reports from eight more repos it found 98% and 99% of the direct sites; on the reports with a site outside the type's directory (17 and 47) the median was 1 unlisted file per listed one for both, 75th percentile 3 and 2.3, where the plain search gave 25 and 21. Recall is an upper bound: a site counts as found when its file has a match at or after the start of the function the tool names. The tool lists a site only when it resolved the type, so these figures do not cover a caller that never names it. The command needs its `.` and `xargs -r`: without `-r` a type no file names turned into the plain search, and without a path `rg` read standard input and hung in one shell. Not run with agents.
- Yaron Minsky, *Effective ML* (2010) — make illegal states unrepresentable. Alexis King, *Parse, Don't Validate* (2019) — the method: parse once into a narrower type instead of validating repeatedly.
- Gabriel Orlanski et al., [SlopCodeBench](https://arxiv.org/abs/2603.24755) (2026) and its CLI [scb-check](https://github.com/gabeorlanski/scb-check) — verbosity and erosion; context-erased iterative evaluation. Sebastian (Earendil), [Measuring the sloppiness of code](https://earendil.com/posts/measuring-code-sloppiness/) (2026-09) — why LLM-as-judge fails on quality, LOC delta as a Goodhart-prone signal, the roughly 2× agent-versus-repo gap.
- Joe Armstrong, [Computer Science — A Guide for the Perplexed](https://files.gotocon.com/uploads/slides/conference_9/360/original/cs_guide_perplexed.pdf), GOTO 2018 — software complexity grows because we build on old stuff; bad code contaminates good code; the reuse-and-responsibility chain; entropy falls only when something forces deletion.
