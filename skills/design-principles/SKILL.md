---
name: design-principles
description: Runs named systems-design checks (single writer, fewest states, never reuse a name, converge on rerun, survive the rollout, implicit state machines, liveness, deadlock freedom, linearizability) when a change adds state, a new legal value of existing state, or a mechanism, moves work to another owner or splits one path in two, touches lifecycle, delete, GC, lock, or migration code, changes a shape another process reads, or patches the same function twice. Use when comparing designs, revisiting a decision after new evidence, investigating a recurring bug or a workaround, or when asked for the big picture (退一步看), "Ask 3 Why", "triggers", "our principles" (按我们原则), or a named principle. Do NOT use for a general diff review of existing code (use code-review), an adversarial proof-by-run review (use interrogate), or naming and glossary work (use domain-modeling).
---

# design-principles

When an event below happens, run its check and put the result in the same message or commit, unasked. On "triggers", or when reviewing a plan or a change to state, storage, or lifecycle for findings, go through every row against the current diff and design. Report the rows that fired, with their results, and name the rest in one line. Principle definitions: `references/principles.md`.

## Three questions first

Run question 1 unasked before planning, proposing new state or a mechanism, or comparing designs. Answer all three when the user asks whether a direction, plan, fix, or set of options fits "our principles" (按我们原则) and names no principle:

1. **Necessity**. State the goal without naming a solution. What already meets it — on current `main`, in sibling repos or tools, in open PRs, local branches, or a plan's deferred list — and what in-flight work shares the same files or ownership boundary? What is the worst case if we never do this work? Which acceptance criterion must fail? Check existing paths and workarounds against the same guarantees before calling it necessary.
2. **Right layer**: which layer owns the fact or failure? Does the proposal fix it there, or patch a symptom somewhere else?
3. **Deletion**: what does this let us delete? If every option adds something, compare "none of these" and a fix at the owning layer.

Then, for a question about direction, run only the trigger rows whose event is present, and name them. Do not walk the table row by row. Offer a candidate: a decision the user already approved changes only when they agree.

## Triggers

| Event | Check |
|---|---|
| Before choosing a design, including after Ask 3 Why | Identify the assumption most likely to invalidate the choice. Run the cheapest safe test that could disprove it. If you cannot test it, flag the uncertainty. |
| A new case, mode, translation or knob | **YAGNI**: name the caller that needs it today. None → leave it out and make the gap visible (a refusal, or a count that holds the gate), not a path nobody runs. |
| New state or mechanism (table, field, status, flag, env var, process, queue, lock, retry, lease, fence) | Name its one job and the existing primitive tried first (when reusing a helper from another path, read its preconditions and sibling callers' guards before calling it). If the worst case without it is "slower" or "one more refetch", defer the optimization. Preserve safety guarantees. For a queue, buffer, cache, pool, retry, or loop that outside input drives, also **name the limit**: cite the bound and the branch taken when it is hit, each as `path:line`, or name what upstream caps it, or say it runs forever by design. No answer is a finding to report; do not add a limiter unasked. For a queue, retry, or lease, also **liveness**: point to the mechanism that keeps the system making progress, or report starvation. |
| New status value, flag, mutable field, or in-place update, in code or in a plan or design doc | **fewest states**: try to derive it from stored facts, fold it into an existing state no reader distinguishes, or make it write-once and change it by writing a new record. Keep it only by naming the reader or transition that acts differently in it. |
| New transitional status or awaited attempt (`pausing`, `flushing`, a job a row waits on) | **attempt is not status**: name the attempt and the writer of every exit, failure included. Key exits on the attempt id; never fake a terminal status to pass an ordering rule. |
| Second fix to a function or predicate, regression, related findings across review rounds, workaround adding a special case, change spreading past the named files, or design debate revisiting the same options | Pause implementation and run **[Ask 3 Why](#ask-3-why)** before choosing a fix. Ask first if the alternative changes design or scope. |
| An existing name gains a meaning: a field, error value, timeout, or config value gains a legal value or combination (non-null but empty, two modes now mixed), work moves to another owner, or one path splits in two (by size, order, caller, sync vs background) | List every reader of the name, with `path:line`, and what it means to each; for a move or split, every error, bound, threshold, result, and comment the moved work reads or returns, asked on each side. Two meanings → **one name, one job**: split the name or classify it where it is produced, not in each reader. For each affected reader, exercise its predicate with the new value and assert the expected behavior. Show the case failing before the fix and passing after. |
| Reviewing lifecycle, storage, or status code, or a plan or design doc that describes one | **implicit state machines**: for each mutable field, file, map, in-memory value, or schedule with no written transition table, list states and transitions with writer (`path:line`, or the plan section) and guard. Walk happy path, attempt failure, ambiguous timeout, crash at each step, late or duplicate executor, concurrent writer, delete mid-flight. Report states with no exit, transitions with two writers, fields whose readers disagree, and mutable fields that could be write-once. Merge states only if every reader can act the same way. Can two reachable histories look identical to the actor at decision time while the action is safe in only one? If so, name the missing evidence and who can supply it. If both can wait, what ends the wait? |
| Designing or reviewing lifecycle, ownership, storage, or recovery changes, related findings before any fix, new evidence about the surrounding system, or a request for the big picture | [Zoom out](#zoom-out). Group findings by cause. Reproduce at the real boundary or label the remaining inference. |
| Delete, cleanup, unlink, GC, ack, or nak code | List every reader and writer of the name (late executors, crash restart, sweepers) and what proves each is done. If the name can later denote another object, fix naming first. |
| Periodic publisher, queue message, lock, or timed call | Write rate x hold time against the hard limit (queue cap, IOPS, library timeout) and the lock order. **Deadlock freedom**: cite the lock order at `path:line` and a concrete scenario that waits forever. If that order lets the scenario happen, it is a finding. |
| A decider acts on a reported measurement (balancer, autoscaler, ejection or failover, rebalancer, adaptive limit) | **feedback lag**: state the signal's age when acted on, how long one action takes to show in the signal, and how many deciders read the same value. Walk one round in which all of them act on one stale reading: where does the load land, and what does the next reading make them do? A pile-up or flip-flop is a finding. Name the fix (bounded step, randomized choice, fresher signal); do not add it unasked. |
| Concurrent storage or CAS API | **linearizability**: check a linearizable client-visible history of this system, not only of its dependencies. |
| Change to a shape another process or stored record reads | **survive the rollout**: walk old writer -> new reader, new writer -> old reader, rollback reading new data. State deploy order and the later contract step. Trace persisted/serialized/cross-process consumers and run the cheapest check that could disprove safety. |
| Tests for a new mechanism or fix | **fails at the boundary**: include one case at the real boundary (real responder, production-shaped data, a fake slower than the timeout, duplicate delivery). |

## Zoom out

Guard against a local optimum for this PR or issue. Before settling a design or verdict, check surrounding code, recent merges (`git log`), open PRs, and linked or sibling issues on the same component, and map the whole lifecycle (create, run, pause/resume, stop, restart, move, delete/GC) with each stage's owner (`path:line` or component):

- **Whole lifecycle, not one step**: does fixing this step push complexity or failure onto another stage, or patch a symptom an earlier stage owns? Which stage has no owner, no exit, or a failure nobody picks up? Do sibling paths (replay, recovery, sweepers, admin paths) apply the same rule to the same fact?
- **Related work**: what recent merge, open PR, or sibling/planned issue touches this state or boundary? Check whether one should subsume or reshape the other instead of building two mechanisms, whether this relies on unlanded work, and whether it holds if the other work lands first, lands late, or is reverted.
- **Production impact**:
  - *Existing data, rollout & rollback*: what happens to records or orphans already in prod today, during mixed old/new execution, and if this change is rolled back after writing?
  - *Blast radius & degraded dependencies*: when a store, queue, or remote call is slow or down, does this widen failure to unrelated hot paths or multiply load and retries?
  - *Detection & recovery*: when it fails in prod, what makes it visible, and what converges stuck state without manual DB surgery?

Trace one failure through the changed step to the user-visible outcome. At each handoff, compare the evidence left behind with the next owner’s actual acceptance check. Does the retry fit the caller’s deadline? If a guard stops unsafe work, follow **the same attempt** after the fault clears: check what stayed protected and who can still finish with the evidence that remains. If the effect can land before acknowledgment, lose the acknowledgment and retry (non-ownership now is not proof this attempt finished). A scheduled retry proves nothing if it skips that state.

Could the change work as designed and still fail the goal, or would fixing the invariant once at the owning stage let us delete more? Keep adjacent problems separate unless they defeat the promised outcome — a one-time rollout or backfill step is not a reason to complicate steady-state code. Report the decision this changed and its evidence; in a plan or design, include a brief lifecycle-and-prod note, while a review keeps its own output format.

## Ask 3 Why

Follow one causal chain. Each question should probe the previous answer.

| Depth | Recurring bug | Design dilemma |
|---|---|---|
| 1 | Why did this happen? Identify the mechanism. | Why do we need this outcome? |
| 2 | Why could that mechanism fail? Identify the assumption it relied on. | Why can't the current design deliver it? |
| 3 | Why does the design allow that assumption to break? | Why does that constraint exist? Which part can we change? |

Separate evidence from inference. Stop early if the cause is established. If a link is uncertain, look for a check that distinguishes competing explanations. Leave the link open if evidence runs out.

Before proposing a fix, name the invariant and who can enforce it. Check which other paths share the failure and identify a test that would have caught it. Offer one design alternative and run the applicable trigger checks. Keep the chain internal unless it changes the recommendation or the user asks for it.

## Output

One line per principle applied, in the final message or the commit body:

```
Principle: <name> → <decision it changed> → <cost accepted>
```

Leave out a name that changed no decision.
