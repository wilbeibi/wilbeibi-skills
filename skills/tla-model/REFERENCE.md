# tla-model reference

## Why the loop, not one-shot generation

- LLM-written specs parse more often than they mean anything. FormaLLM (205 specs, 30 models) reports that the best open-model strategy reached 26.6% syntactically valid and 8.6% passing TLC [9].
- Plausible and wrong: SysMoBench found models that restate textbook Raft/ZAB instead of etcd/ZooKeeper's real action split. They allow states the code cannot reach and merge steps the code does interleave [10].
- Agent specs contain their own bugs. In one K8s device-plugin report, TLC found a real lease-authorization gap *and* two bugs in the spec the agent had just written [16].
- Modeling is not automatically useful. In a 160-run Zstd rewrite experiment, agents built a TLA+ model 159 times and no model finding ever changed the Rust code: agents model where it is easy, not where bugs live [17]. Hence the brief's question slot and the event→action table.
- Agents fix violations by assuming the bug away. Asked to fix a race, Claude 3.7 suggested declaring races acceptable or adding a constraint that they never happen. The fix is to specify the mechanism that prevents them [20].
- Specs derived from code leave out coordination mechanisms. In one Azure Storage spec an agent wrote from code, human review found a missing etag check and git history found a missing pessimistic lock [21].
- Asked to "fix my spec" after a mutual-exclusion violation, ChatGPT swapped the design for textbook Peterson's algorithm and dropped two PlusCal labels [23].
- Counterexamples can be artifacts of the abstraction. Deciding whether a trace is reachable in the real system is the hard part [18].
- Invariant mutation is the cheapest guard against tautologies. TLA-Prover counts a property as meaningful only if a mutated property is caught [14].

## Failure modes and the gate that catches them

| Failure | Symptom | Gate |
|---|---|---|
| Parses, means nothing | SANY clean, config/runtime error | run `check` every layer |
| Tautological property | green whatever you change | step 5 mutants |
| Dead model | few distinct states, action never fired | witness traces and mutants (vacuity is not checked) |
| Scenario unreachable | green, every action fires, the question's case never arises | `NoX == ~Scenario` witness trace |
| Safe by refusing work | every invariant green; nothing ever commits | success-path witness |
| Safe by never finishing | `done => P` green while a mutant keeps `done` false | liveness property that `done` is reached |
| Blind to known bugs | still green with a historical fix reverted | step 5 bug-history mutants |
| Textbook protocol instead of the code | trace validation fails; reviewers can't map actions | event→action table citing code by symbol |
| Atomicity too coarse | race never appears; a PlusCal label is missing | split read/write where others can interleave |
| Bug assumed away | new guard with no code check behind it | guard cites its code check by symbol, or user sign-off |
| Timing modeled literally | clock or sleep counters; state space explodes | sleeps, backoff, randomness as nondeterminism |
| Fairness hides a bug | adding `SF` turns it green | mechanism comment per fairness term |
| `CONSTRAINT` hides a bug | green only under bounds | list constraints as assumptions; widen the matrix |
| Small-model overreach | "2 nodes pass, so correct" | report states the bounds; parametric claims need proof |
| Agent weakens the property | property edits land alongside model edits | one change per round; property edits need sign-off |
| cfg wiring | `.tla` right, cfg checks the wrong thing | review cfgs with the spec |
| Erased violation missed | green although two leaders held one term at different times | invariant over a history variable (neon `ElectionSafetyFull`) |
| Mutants too crude | every deleted guard KILLED, yet a plausible weaker design passes | swap in the weaker design (kv9's ReadIndex control, neon's `FormsBadQuorum`) |
| Exclusion hides a bug | out-of-scope item with no code check behind it | brief cites the rejecting check per exclusion (neon `ProposerAcceptorStatic.tla:15-17` ↔ `safekeeper.rs:1164`) |
| `Init` narrows the search | fixed membership or empty logs not reported | report lists every `Init` restriction as a bound |
| Spec–code drift | model no longer matches after refactors | trace replay in CI; mapping review on change |

## State space

- Start with the smallest non-trivial instance: 2–3 processes, 2 values, queue bound 1–2, one fault, one recovery.
- Use model values for identifiers.
- Cut variables that no property reads.
- Split a huge model into an abstract spec and a refined one.
- `CONSTRAINT` restricts what is explored, so a green result covers only the kept states; report every bound.
- `--tlc-args -simulate num=N -depth D` finds shallow bugs fast in models too large to exhaust. It is not evidence of absence.
- Liveness counterexamples are a stem plus a loop, and the checker does not guarantee they are the shortest. On TLC 2.19 they were not the same twice either: three fresh searches of one cfg with `--workers 1` gave three different traces to the same stuck state, one of them a state shorter (2026-12-02). Describe the trace of one recorded run and keep its log. `tlc.py` reprints a kept result, and a comment-only edit of a module keeps it, so correct a citation without losing the trace a counterexample file describes. A safety trace from `--workers 1` did repeat.

## Reductions

`SYMMETRY` merges states that differ only by a permutation of model values; `VIEW Expr` merges states with the same value of `Expr`. Both change what a distinct-state count means, and either can hide a behaviour, so treat each as a model change of its own.

- Try `SYMMETRY` first: it merges only states that are equal up to renaming. Keep it out of liveness cfgs (step 4).
- Write a view as the full variable tuple with only the changed entries replaced (`<<queue, held, last[1] # NoOne>>`). A view that leaves a variable out merges states that differ in it, silently.
- Before trusting a view, check that a view of every variable (`AllVars == vars`, then `VIEW AllVars`) gives the count without a view on a small cfg.
- Before trusting a new checker version, rerun the pinned counts of `examples/SymToy*.cfg`; `scripts/test_tlc.sh` does. On everystate 0.4.6 (2026-12-04) the toy, with process ids nested in a sequence, a set, and a tuple, has 208 distinct states; `SYMMETRY` gives 39 and a view dropping one variable 54, each equal to a brute-force count, so this version permutes nested model values. Both together give 26, not the 14 orbits of the 54 view values: combined, they merge less than the two would if they composed.
- Measure each reduction on the smallest cfg with the instance count that matters. Yields reported in one suite: key symmetry 1.8-2.0x on two instances; a view of dead data 36-44% on one instance and 1.5% on two; a view of a value 18% on one and about 1% on two, at more memory per state. Three rounds of these took 65 minutes for a combined factor of about 2 on two instances, and the search still did not finish; splitting the fault budget three ways let two of the three searches finish.
- A reduction that relies on an invariant (a view that drops data only a broken state would read) makes a mutant that breaks that invariant meaningless: run such a mutant on a cfg without the reduction.
- A trace found under a reduction may not be one behaviour of the spec. Replay every counterexample on a cfg without `SYMMETRY` or `VIEW` before classing it.
- Not run here: whether an action property is checked against the real successor or the merged one. Check it on a toy before relying on one under a view.

## Checker gotchas

- Known limit: everystate checks liveness single-threaded with the whole state graph in memory and no cap (its issues #16, #20, #101): about 2.9 GB at 880k states (0.4.6, 2026-12-03). A large liveness cfg is bounded by memory; shrink it before raising `--budget`.
- Safety searches hold their states in memory too, and memory per state is not constant: one everystate 0.4.6 search finished 44.5M distinct states in about 4.3 GB, while another needed 18.9 GB at 54.7M with 16.4M queued, and rose from 3.6 to 19.9 GB in 77 seconds (2026-12-04). Keep `--mem-budget` on; start the next search only after the last one's memory is back.
- everystate reports no action coverage (it accepts and ignores `-coverage`, its issue #92), so `tlc.py check` does not check vacuity: an action that never fires goes unflagged. Counterexamples, witness traces, and mutants are the main evidence. `tlc.py fired Spec.tla -c <cfgs>` lists the actions the kept traces of those cfgs fire. An action no trace fires is not shown dead: replace its body with `FALSE` on a clean cfg; a smaller generated-state count shows it fired there.
- The `-deadlock` flag turns deadlock checking **off**. `CHECK_DEADLOCK` in the cfg is the explicit switch.
- `-simulate` never reports deadlock; use BFS when deadlock matters.
- `SYMMETRY` takes a named operator (`Sym == Permutations(Nodes)`), not an inline expression.
- Model values and strings have no portable `<`; map identifiers to integers when order matters.
- Action substitution (`A <- MCA`) needs matching arity; otherwise define `MCNext`/`MCSpec` in a wrapper module.
- Without fairness, `P ~> Q` fails by stuttering; it does not pass vacuously (checked on TLC 2.19).
- `UNCHANGED B!vars`, with `B == INSTANCE M`, fails when TLC evaluates it: "the identifier x is either undefined or not an operator", reported at the `INSTANCE` line. Write the tuple out in the instantiating module (`bvars == <<x, y>>`). Other uses of `B!Op`, a `LET`-bound argument included, are fine (four-line reproduction on TLC 2.19, 2026-12-02). everystate 0.4.6 accepts `UNCHANGED B!vars` (2026-12-03), so a spec that must also run on TLC still needs the tuple.

## Beyond explicit-state checking

- **Apalache** checks symbolically with SMT. It suits unbounded integers, larger parameter spaces, and checking that an inductive invariant `Inv` satisfies `Init => Inv` and `Inv /\ Next => Inv'`, which gives a result for all reachable states rather than a bounded search. It needs type annotations.
- **TLAPS** is for a claim that must hold for every N. Write the inductive invariant first, then check it with everystate or Apalache on small N before proving it.

## Linking spec to code

**Citations that survive edits.** Of seven open-source projects that keep TLA+, FizzBee, or P specs (neon, cockroach, mongo, cellule, turso, slatedb, 3FS), none cites a line number; they name symbols and link the design doc, and cellule keeps a table from each code symbol to its model element, abstraction, and safety consequence. A line moves with every edit above it, so a whole-file diff flags everything and a line citation silently points elsewhere. `scripts/drift.py check` compares each cited function, constant, or type by its syntax tree, comments and layout ignored. It checks only what `SYMBOLS` lists, so it also reports `uncited` each `path::Name` the spec directory's `.md` and `.tla` files cite that `SYMBOLS` lacks: an assumption whose code changes unflagged is where a model drifts silently. Its `suggest` marks a bare `:N` for review: in one suite, 7 of 15 items reached only through bare citations belonged to another file named earlier in the sentence.

**Atomicity audit.** "One transaction is one step" holds only when every read that decides the transaction is under a lock every writer of that fact takes, or is re-checked by the write itself. In one suite, a read-by-read audit of the steps modeled that way found four that were not: three statements outside any transaction, a second writer of a guarded fact that skipped the guard's checks, a status that a late write restores by design, and a release spread over three transactions. Each was a place the model was more atomic than the code.

**Refinement.** Keep an abstract spec with only externally observable behavior. Map its variables from the detailed spec, then check the mapping as a temporal property:

```tla
abstractCommitted == {e \in Entries : Cardinality({n \in Nodes : e \in durableLog[n]}) >= Quorum}
A == INSTANCE AbstractSpec WITH committed <- abstractCommitted, leader <- abstractLeader
Refinement == A!Spec          \* in the detailed cfg: PROPERTY Refinement
```

Steps that exist only in the detailed spec must stutter on the abstract variables. See the Paxos → Voting refinement in tlaplus/Examples [8].

**Trace validation.**
1. At each point where a spec action takes effect (inside the lock, after the durable write), log one JSON line: the action, its parameters, and the values of the variables that code can see. One `observe(action, params, state)` helper, off unless an environment variable names the log file, keeps the hooks small. The brief's "Observable from logs?" column says which variables to log.
2. Merge per-process logs into one causally ordered trace.
3. Check it: `scripts/tlc.py trace Spec.tla -c Trace.cfg run.jsonl`. Exit 0 conforms, 1 names the first line that no behavior matches and prints one that reaches the line before it, 2 no step constrains state, 3 bad log or checker error.

```json
{"state": {"lock": "None", "status": {"c1": "idle", "c2": "idle"}}}
{"action": "Request", "params": ["c1"], "state": {"status[c1]": "want"}}
{"action": "Grant", "params": ["c1"], "state": {"lock": "c1"}}
```

- The first line is the initial state; every later line is one step, and `state` is after it. Omitted variables are unconstrained, so a log of actions alone checks little. A process logs its own slice with a key such as `"status[c1]"`.
- Values: a string naming one of the cfg's model values becomes that model value, any other string stays a string. Lists are sequences; objects are functions or records. Log a set through an expression: `"c1 \\in holders": true`.
- Give the trace its own cfg when the run uses more clients or values than the checked model: only its `CONSTANTS` are read. Use `--init`/`--next` when the predicates have other names.
- Each step must satisfy the named action and `Next`. Unlogged steps are not supported: log the step, or merge it into its neighbour in the spec. Allowing hidden steps would let the checker explain a bug with a crash that never happened.
- Other keys (timestamps, pids) are ignored, so a newer logger still works with an older checker.

Run it on a deliberately broken build or an edited log too; a check that has never failed proves nothing. In the reports covered, trace validation found spec–implementation divergence in all 7 systems [7]. A passing trace shows only that the observed runs are allowed. It cannot rule out states the spec allows that the code never reaches, which the event→action review has to catch.

**Model-based testing** goes the other way: sample behaviors from the spec, replay each against the implementation, and compare state after every step. It is easier to build than trace validation, but it tests only the values and sizes the model's bounds allow [22].

**Code-level repro.** Replay a design counterexample as a deterministic test or fault-injection run before fixing the code. This follows the Specula pipeline: code analysis → spec → harness → validation → bug confirmation [13].

## Review checklist

Give the reviewer the brief, the spec, the cfgs, and the report, with no authoring context. They answer each item with evidence:

1. Does every action match an event at the cited symbol? Can anything interleave inside an action? Does any guard read state the acting process cannot see at that step?
2. Can the code do something that no action allows?
3. Does every requirement have a property, and would each property fail on the plain-words violation in the brief?
4. Is every fairness term backed by a real mechanism? What breaks if it is removed?
5. Which behaviors are removed by bounds, `CONSTRAINT`, or exclusions? Do any of them matter for the question?
6. Does any report sentence claim more than the bounds support?
7. Was any property weakened, or any fairness, constraint, or uncited guard added, in the same round as a model fix?

## Prior art and deliberate differences

- **tlaplus/AgentSkills** [12] (read 2026-09-23; rechecked 2026-11-26, no commits since 2026-02-04): `from-source`, `add-variable`, `split-action`. Useful edit recipes: a new variable must reach `Init`, `vars`, `TypeOK`, and every `UNCHANGED`; a split action adds a `pc` state and keeps the original destination. It proposes properties but has no mutation or counterexample-classification gate.
- **Specula** [13] (read 2026-09-23): the model for bug archaeology, counter-bounded faults, one hunting cfg per scenario, and mandatory executed repros. It revises invariants autonomously; this skill requires sign-off for property changes instead, because an agent weakening a property is the failure it most needs to prevent. Its gotcha that `~>` passes without fairness is wrong; see above.
- **everystate** [27] (0.4.6, run against TLC on 2026-12-03): a Rust reimplementation of TLC with a `conform` command. The checker `tlc.py` runs, because it needs no Java: on 41 cfgs (MiniLock, turso, Skipper, neon, cellule) its verdicts and generated/distinct counts matched TLC's. 0.4.1 missed invariant violations (its issue #18; the maintainer says 0.4.2 fixes it, not checked here), hence the pinned version. Adopted for `tlc.py trace`: the JSON Lines shape and the partial state. Not adopted from `conform`: `-hidden` steps, which can be any action, including faults.
- **celld** [28] (`docs/testing.md` at 10cb130, read 2026-12-01; specs not public, not run): model checking against v0.1.0 found four bugs and a split-brain that lost an acknowledged write, none caught by review or tests. The model grants a linearizable store and perfect clocks, so each counterexample needs no anomaly. Most cfgs pin a failing verdict; code guards cite the spec and failing cfg they answer (`ltx_repl.rs:1704`). One verdict showed a seal defended no promise, and the seal was removed. Specs stay out of CI with a delta ledger, because a silently stale gate is worse than none. Adopted: the best-case environment, guard comments, removal candidates, and the ledger.

## Worked examples

Read a real distributed-infra spec before writing one. Copy what each is cited for here, not everything in it. Skipper, kv9, and neon are also where step 5's mutants and `tlc.py`'s baseline and completion checks come from.

- **Skipper** [25] (DB-lease workflow engine): [`formal/tla/`](https://github.com/airbnb/skipper/tree/151991859ee27dae78bd3b1639c729f3cb452a59/formal/tla). Each cfg in `models/` opens with `\* expect: ok` or the property it must violate, and `check.sh` fails CI on any mismatch; all 13 matched through `tlc.py check` on TLC on 2026-11-26. Two must-fail cfgs switch a shipped fix off with a constant: `pr12_regression.cfg` (skipper#12, `RunningIsDriven`) and `start_race_unguarded.cfg` (`NoOverlappingRuns`). Three keep open bugs failing, so a fix must flip their `expect:` line in the same change. Clean cfgs switch features off with constants, leaving 12–14 actions unfired in each of the four checked. `trace/` checks logs from real test runs against the spec; a canary branch that removed the #12 fix and its unit test went red only there. Liveness is never checked in CI.
- **kv9** [24] (Raft KV store): [`proofs/tla/`](https://github.com/c4pt0r/kv9/tree/95a126c9bc21d7b082f86f2d47c93f5b9b81434d/proofs/tla), run by [`scripts/check-tla.py`](https://github.com/c4pt0r/kv9/blob/95a126c9bc21d7b082f86f2d47c93f5b9b81434d/scripts/check-tla.py), which fails closed: a clean result needs TLC's completion message, an empty queue, and every action covered. Each negative control has a baseline, one isolated change, and the counterexample it must produce, checked against the bad-outcome property alone; its four `MetadataDistinct.cfg` controls, run through `tlc.py mutant`, are each `KILLED` by the property kv9 expects (on TLC, 2026-12-01). Controls replace a fix with the weaker design a reasonable engineer would pick (an ordered barrier becomes a ReadIndex-style read), not only a deleted guard; see `docs/METADATA-PLANNING.md` and `proofs/tla/ready/README.md`. Witnesses read history-only variables that no action reads.
- **Neon safekeeper** [26] (Paxos-style WAL replication): [`safekeeper/spec/`](https://github.com/neondatabase/neon/tree/fa504217c61bbcaf5c512d75830564541f917f8f/safekeeper/spec). Copy the MC wrapper per spec (`tlc.py mutant` edits the base module through it), the bounds in each cfg name (`p2_a3_t2_l2`: proposers, acceptors, terms, log length), and `ElectionSafetyFull`, which counts leaders over a history variable because a second leader can hide a log divergence. Swapping the shipped `FormsBadQuorum` into `BecomeLeader` is a mutant that `ElectionSafetyFull` kills (checked here on TLC, 2026-11-26). Do not copy the rest: it is safety-only and hand-run, its `tlc-results/` predate the current spec, and every cfg sets `CHECK_DEADLOCK FALSE` without a reason.

`examples/MiniLock.tla` has comments mapping actions to events, properties to requirements, and fairness to mechanisms. It comes with separate safety (`MiniLock.cfg`) and liveness (`MiniLockLive.cfg`) configs. `examples/SymToy.tla` is not a protocol: its cfgs pin the distinct-state counts with and without `SYMMETRY` and `VIEW` ([Reductions](#reductions)).

## Sources

Collected 2026-09 through Hermes research; [12] and [13] were read directly, [20]–[23] on 2026-11-26, [24]–[26] from local clones on 2026-11-26, and [27] from a local clone on 2026-11-28. The X posts and [20]–[22] are practitioner reports without published specs or reproductions, and [22] is a vendor interview; [23] is a demo on a textbook problem.

[1] TLC model checker — https://docs.tlapl.us/using:tlc:start
[2] TLC config files — https://docs.tlapl.us/using:tlc:config_file
[3] Lamport, Safety, Liveness, and Fairness — https://lamport.azurewebsites.net/tla/safety-liveness.pdf
[4] PlusCal tutorial, atomicity (session 7) — https://lamport.azurewebsites.net/tla/tutorial/session7.html
[5] PlusCal tutorial, fairness (session 9) — https://lamport.azurewebsites.net/tla/tutorial/session9.html
[6] How AWS uses formal methods — https://lamport.azurewebsites.net/tla/amazon-excerpt.html
[7] Kuppe, Validating System Executions with the TLA+ Tools (TLA+ Conf 2024) — http://conf.tlapl.us/2024/MarkusAKuppe-ValidatingSystemExecutionsWithTheTLAPlusTools.pdf
[8] Paxos refinement example — https://github.com/tlaplus/Examples/blob/master/specifications/Paxos/Paxos.tla
[9] Can LLMs Write Correct TLA+ Specifications? — https://arxiv.org/html/2606.05792
[10] Can LLMs Model Real-World Systems in TLA+? (SIGOPS) — https://www.sigops.org/2026/can-llms-model-real-world-systems-in-tla/
[11] Konnov, Interactive Symbolic Testing with TLA+, Apalache, and LLMs — https://conf.tlapl.us/2026-etaps/konnov-2026.pdf
[12] TLA+ AgentSkills — https://github.com/tlaplus/AgentSkills
[13] Specula — https://github.com/specula-org/Specula
[14] TLA-Prover — https://arxiv.org/html/2606.06133
[15] IronFleet — https://www.microsoft.com/en-us/research/wp-content/uploads/2015/10/ironfleet.pdf
[16] @bilby91, K8s device plugin — https://x.com/bilby91/status/2096982546869272828
[17] Dan Luu, agentic testing (Zstd rewrite experiment) — https://danluu.com/agentic-testing/
[18] @thegeeknarrator on counterexample realism — https://x.com/thegeeknarrator/status/2087255820077523443
[19] Vanlightly, Continuity.tla with modeling notes — https://github.com/Vanlightly/s3-wal-collection/blob/main/cursor/Continuity.tla
[20] Wayne, AI is a gamechanger for TLA+ users (2025-06) — https://buttondown.com/hillelwayne/archive/ai-is-a-gamechanger-for-tla-users/
[21] Huang, The Coming AI Revolution in Distributed Systems (2025-05) — https://zfhuang99.github.io/github%20copilot/formal%20verification/tla+/2025/05/24/ai-revolution-in-distributed-systems.html
[22] Moreira (Quint) on the Stack Overflow Podcast, AI says you're right, formal methods say you're wrong (2026-10) — https://stackoverflow.blog/2026/10/16/formal-methods-say-you-re-wrong/
[23] Roohitavaf, Genefication (2025-01) — https://www.mydistributed.systems/2025/01/genefication.html
[24] Huang, kv9 — https://github.com/c4pt0r/kv9
[25] Airbnb, Skipper formal models (`formal/tla`) — https://github.com/airbnb/skipper
[26] Neon safekeeper spec (`safekeeper/spec`) — https://github.com/neondatabase/neon
[27] Carey, everystate — https://github.com/mattzcarey/everystate
[28] Deno, celld testing notes — https://github.com/denoland/celld/blob/10cb1303dac710dcb3b557e318e08c855261f68b/docs/testing.md
