# Modeling brief: <system / component>

Write this before any TLA+. Every REQUIRED slot must be filled and confirmed by the user.

## Question (REQUIRED)
The one design question this model answers, e.g. "Can two writers both believe they own the WAL after a lease handoff?"
The component, protocol phase, or concurrency structure in scope.

## Bug history (REQUIRED)
| Mechanism | Evidence (commit, issue, file:line) | Modeled by |
|---|---|---|
| Non-atomic persist then ack: crash window | abc123, #412 | Persist split into Write + Fsync |

Group by mechanism, not by file. Also list deviations from the reference algorithm. "None found" needs the search you ran.

## Bad outcomes (REQUIRED, 3–7)
| id | Must never / must eventually happen | Why it matters |
|---|---|---|
| R1 | Two nodes commit different values at the same index | Data loss |

## Fault and environment model (REQUIRED, answer every row)
| Aspect | Allowed? | Source (code, config, SLA) |
|---|---|---|
| Message loss / duplication / reordering | | |
| Process crash; restart with which state (disk, memory) | | |
| Storage: what is durable after a crash; torn writes | | |
| Clocks and timeouts: trusted? bounded skew? | | |
| Concurrent clients or operations | | |
| Partial failure of external dependencies (object store, DB) | | |

Where the question does not hinge on an anomaly, grant the environment its best case (linearizable store, synchronized clocks): a counterexample then needs no anomaly, so if its steps map to code it is a design bug. List each grant under assumptions.

## State (REQUIRED)
| Code field or resource | TLA+ variable | Abstraction and why | Observable from logs? |
|---|---|---|---|

Sleeps, backoff delays, and random choices become nondeterminism (an action that may fire, an `\E` choice), not clock variables; counters that bound faults are still fine. Model time explicitly only when the question depends on it, such as lease expiry under clock skew.

## Events → actions (REQUIRED, from the code, cite file:line)
| Implementation event | file:line | TLA+ action | Atomic in code? What can interleave inside it? |
|---|---|---|---|

Split an action wherever another process can observe or act between its read and its write.
Merge steps only when nothing can observe the intermediate state.

## Properties (REQUIRED)
| Req | Property name | Kind (invariant / action property / liveness) | Violating behavior in plain words |
|---|---|---|---|
| R1 | NoDivergentCommit | invariant | n1 commits v1 at i=3, then n2 commits v2 at i=3 |

For each liveness property, name the fairness it needs and the mechanism that provides it.
When modeling a register, replica, or storage API, check linearizability of this system (a linearizable client-visible history), not only of its dependencies.

## Out of scope (REQUIRED)
What is deliberately not modeled. For each exclusion, cite the code check that rejects the excluded behavior (`file:line`), or say why it cannot matter for this question; an exclusion with neither assumes the bug away.

## Bounds matrix
| cfg | Constants | Faults on | Covers which edge case |
|---|---|---|---|
| small | 2 nodes, 2 values, queue ≤ 1 | crash ×1 | basic handoff |
| wide | 3 nodes, 2 values, queue ≤ 2 | crash ×1, dup | quorum overlap |

## Open questions for the user
List every case the code leaves undefined that the spec must decide, such as an event arriving in an unexpected state or an error with no handler. Each one is a finding, so ask the user instead of choosing a behavior.
- …
