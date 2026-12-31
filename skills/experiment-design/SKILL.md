---
name: experiment-design
description: Designs experiments and checks statistical claims from samples. Use when planning A/B tests or agent evals, sizing a sample, extrapolating production logs, or deciding whether a rollout caused a change. Do NOT use for bottleneck diagnosis (use perf-diagnosis), timing harness checks (use benchmark-checklist), chart rendering (use dataviz), or simple counts and rates.
---

# Experiment design

Start with the decision. If the question ends at a count or rate for the observed records, give it and stop.

Before collecting data, fix the primary outcome, smallest change worth acting on, and stopping rule. For existing data, distinguish planned tests from patterns noticed afterward. Keep the checks that could change the answer.

| Question | What to establish |
|---|---|
| What quantity would change the decision? | Name the population, time horizon, unit and denominator. A typical host and a typical request weight busy hosts differently. |
| Who could enter the sample? | Trace inclusion from the source through filters and joins. Count missing, unfinished and excluded units. If the target is only visible through a proxy, bound its errors or narrow the claim. |
| What varies independently? | Count both observations and independent units. Preserve pairs, repeated cases and shared hosts or time windows in the analysis. |
| What makes the comparison credible? | Identify assignment and a plausible alternative explanation. For a rollout, check changes within comparable groups and recompute at a common mix. |
| How much can the data resolve? | Compare a defensible uncertainty interval or bound with the decision threshold. A noisy tie can still allow a worthwhile gain or serious harm. |
| What could reverse the decision? | Vary the most consequential plausible assumption. Show the revised number, or identify the missing observation that would settle it. |

Read only the relevant section of [Methods](references/methods.md) for sampling weights, incomplete outcomes, paired evals, rollout effects, uncertainty or sample size.

Lead with the decision and its scope. Give the estimate, denominator and the check most likely to change it. If the evidence cannot decide, give the strongest narrower claim and the cheapest useful next measurement. For a plan, specify what result would change the action.
