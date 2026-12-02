---
name: tla-model
description: Models concurrent and distributed designs in TLA+ or PlusCal and checks them with the TLC model checker. Use when asked to write, review, or debug a TLA+ spec, .tla/.cfg files, or TLC output, or to model-check or formally verify a protocol, lock, lease, consensus, replication, WAL, retry, or race condition. Do NOT use for unit or property-based tests (use test-writing), a click-through demo of a proposed state model (use state-prototype), a reader's chart of a checked model (use statechart), a verify skill kept in a repo (use create-formal-verification-skill), or Lean, Coq, Dafny, or Verus proofs.
compatibility: uv (scripts/tlc.py runs as a uv script, Python 3.10+, no dependencies); Java 11+ and tla2tools.jar (scripts/tlc.py fetch downloads it).
---

# tla-model

The deliverable is a checked argument, not a `.tla` file: every property traces to a requirement, every action to an implementation event, and every green result survives mutation.

## Setup

```bash
scripts/tlc.py check examples/MiniLock.tla -c examples/MiniLock.cfg   # expect "result: clean", exit 0
scripts/tlc.py fetch            # if tla2tools.jar is missing: the v1.8.0 pre-release; or set TLA2TOOLS_JAR
```

Missing Java: ask the user to install a JRE 11+; do not download one. `scripts/test_tlc.sh` self-tests the helper. Run TLC only through `tlc.py`; raw TLC flags go after `--tlc-args`. PlusCal: everything between two labels is one atomic step, so put a label wherever another process can interleave; run `scripts/tlc.py translate Spec.tla` before every check.

`tlc.py check` prints result, state counts, per-action coverage, the full trace, and `VACUITY:` flags. Exit 0 clean, 1 violation, 2 vacuous, 3 setup/parse error, no finished check, or a search its budget stopped. `tlc.py mutant` first checks that the unmutated copy is clean on the cfg, then applies one exact-match edit to any module the spec loads (an MC wrapper's base module works), checks the mutant against the `--expect` property alone, and exits 0 only when that property catches it (`KILLED`).

Long searches: one runs at a time per machine, and a second call queues and says so on stderr. After a minute a search prints `progress:` lines; a queue still growing after a few minutes will not finish at these bounds, so shrink a bound instead of waiting. `--budget SECS` (default 900, 0 for none) stops it with `result: budget`. Run anything you expect to pass two minutes in the background. An unchanged spec, cfg, and jar reprint the kept result with a `cached:` line, so a matrix rerun costs only what changed; a mutant reuses its baseline and, when repeated, its own search. Comments are not compared, so fixing one costs no search; `--fresh` searches again.

A question about an existing spec or TLC output needs only `check` and the matching step below. Create files only when asked to model or verify a system. Keep that work in `spec/` beside the code: `modeling-brief.md`, `<Name>.tla`, one cfg per concern, `cex/`, `report.md`.

## Loop

In a modeling effort (not a one-off question), after each step, not in a batch at the end, run `scripts/tlc.py step N changed|none|skipped`: `changed` if it altered the model, a property, a cfg, the code, or the user's answer. This log decides which steps the skill keeps. If any `tlc.py` call runs in a sandbox, give every call of the effort, `step` included, the same `TLA_MODEL_SESSION`, and copy the sandbox's `runs.jsonl` back before it goes away.

1. **Brief before spec.** Fill [BRIEF-TEMPLATE.md](BRIEF-TEMPLATE.md) into `spec/modeling-brief.md`. Aim the question where bugs have lived: search `git log` and the issue tracker for fix, race, crash, deadlock, corrupt, and stale on the core files, group the hits by mechanism, and note where the code departs from the reference algorithm. If the bugs need no interleaving, crash, or fault, and small inputs to the real code can be enumerated, stop and recommend exhausting the code (test-writing) instead. Build the event→action table from the code you read, citing `file:line`, not from the paper the design resembles; a textbook Raft is not the user's Raft. List every open question and stop until the user answers. *Done:* every REQUIRED slot filled; the user has confirmed the fault model, atomicity, and exclusions.
2. **Grow the spec one layer at a time**: variables → `TypeOK` → `Init` → one named action → `Next`, then the next action. Run `check` after each layer. Give each action a comment naming its implementation event. *Done:* clean, no `VACUITY` flags, every action fired.
3. **Safety.** Add the invariants from the brief to a safety cfg. Any violation other than a witness goes to step 6.
   - Keep `CHECK_DEADLOCK TRUE`; turn it off only when termination is the intended end state, and say so.
   - Check a rule about what may ever happen (one leader per term, one value per index) over a history variable that records each event and that no action reads: an invariant over current state misses a violation a later step erases.
   - Bound fault injections (crashes, drops, timeouts) with counters; leave normal operations unbounded.
   - Run the bounds matrix from the brief, smallest first, plus one tight cfg per bug-history mechanism. A tight cfg that switches features off with constants names their actions on a `\* disabled: Crash, Requeue` line so `check` stops flagging them; list each action only after reading the constant that gates it.
   - Witness each scenario, because a green run proves nothing about one the model never reaches: define `NoX == ~Scenario`, make `NoX` the only invariant of its own cfg, expect `result: safety (NoX)`, and read the trace.
   - Witness the success path too (two writes both commit): a model that refuses all work satisfies every safety property.

   *Done:* every brief property is enabled in at least one cfg, checked by reading the cfgs; every action fires in at least one cfg; the question, the success path, and each bug-history mechanism have a witness trace, and the user has confirmed the question's trace is the case they meant.
4. **Liveness, only after safety is clean.** Use one cfg per temporal property: TLC does not name which temporal property failed. Never use `SYMMETRY` in a liveness cfg. Each `WF`/`SF` term carries a comment naming the real mechanism behind it (FIFO queue, retransmit, lease expiry). If no mechanism exists, delete the term and report the starvation trace as a finding.
5. **Prove the properties bite.** Start with the bug history: revert each historical fix in the model (a mutant, or a constant that switches the fix off) and expect the violation that bug caused ([real examples](REFERENCE.md#worked-examples)). A property that stays green there misses a bug the code really had. Then, for each invariant, delete the guard it depends on, and swap each fix for the weaker design a reasonable engineer would pick (a quorum that need not overlap, a read that skips the barrier): a deleted guard only shows the property notices an obviously broken model. For each liveness property, drop its fairness term:
   ```bash
   scripts/tlc.py mutant spec/Lock.tla -c spec/Safety.cfg --replace '/\ lock = None' '/\ TRUE' --expect Mutex
   ```
   `OLD` must match exactly once, so include the neighbouring text if it doesn't. `--expect` must be an invariant or property the cfg lists, or `deadlock` on a cfg that checks it. A mutant that no longer parses exits 3 and proves nothing. A `SURVIVED` result means the property is too weak, redundant, or guards an unreachable action. When a whole mechanism is deleted and every brief property stays green, the mechanism may defend nothing the system promises: once the user confirms the properties cover the promises, report it as a removal candidate. Make an unreachable action reachable in the model; a stronger or deleted property needs the user's approval (step 6). *Done:* every reverted bug-history fix reproduces its violation, every property has at least one `KILLED` mutant, and every weaker-design swap is `KILLED` or reported as `SURVIVED`, all recorded in the report.
6. **Counterexample loop.** Write each violation to `spec/cex/NNN.md` from [CEX-TEMPLATE.md](CEX-TEMPLATE.md): the first bad state, the code event and allowed fault behind each step, and the class (design, spec, property, config/bounds, mapping, or fairness/assumption).
   - REQUIRED: change exactly one of model, property, or cfg per round. Replay the trace, then rerun the whole matrix.
   - REQUIRED: a guard added in a round cites the code check it models (lock, CAS, version or etag compare) at `file:line`. Only for a design-class fix (step 7) may it name the mechanism the code will gain instead. A guard with neither assumes the race away.
   - Never weaken, strengthen, or delete a property, or add fairness or a `CONSTRAINT` to turn a run green, without the user's approval.
7. **Back to code.** A design-class counterexample is confirmed only when a test or fault-injection run against the implementation reproduces it and has actually been run. Otherwise report it as unconfirmed with the missing step. Check a proposed fix in the model before it lands in code: make it the round's one change and rerun the matrix; a rejected fix comes with the trace it misses. Keep the reproducing test as a committed regression, one step per model step (test-writing). Keep the counterexample as a cfg that switches the fix off and must fail, and comment the code guard with the spec and that cfg (`Lock.tla`, `NoFence`), so whoever deletes the guard knows what to rerun. To show a counterexample or the checked model to a reader, use statechart. For high-stakes specs, add refinement, or log real runs and check each one with `scripts/tlc.py trace` ([REFERENCE.md](REFERENCE.md#linking-spec-to-code)).
8. **Independent review.** Hand only the brief, spec, cfgs, and report to a reviewer with fresh context, such as a new session or another person. Ask them to attack it with the review checklist in [REFERENCE.md](REFERENCE.md#review-checklist) and to write the findings to `spec/review.md`, so a reviewer session that ends before it reports loses nothing. Fold the findings into step 6.

## Report (`spec/report.md`)

- Per cfg: TLC version, spec and code revision, constants and bounds, generated/distinct states, depth, and result, copied from one final run of the whole matrix, never typed from an earlier run.
- Mutants: each property, its mutation, and KILLED/SURVIVED; each reverted bug-history fix and the violation it reproduced.
- Witnesses: each scenario, its cfg, trace length, and whether the user confirmed it.
- Counterexamples: id, class, confirmed or unconfirmed, fix, and linked test or issue.
- Assumptions in force: fault model, atomicity choices, every fairness term and its mechanism, every `CONSTRAINT`, every restriction `Init` adds beyond the code's real start state (fixed membership, empty logs), and every `disabled` action with the constant that gates it.
- Not verified: behaviors outside the bounds or exclusions, any claim that needs a parametric proof (TLAPS or an inductive invariant), and a delta ledger of each place the model is weaker than or lags the code, updated in the change that moves the protocol.

Claim only what the report shows, and never call a green run a proof: "No counterexample with 3 nodes, 2 values, queue ≤ 2" is the strongest sentence it supports.
