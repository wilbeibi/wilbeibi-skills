---
name: benchmark-checklist
description: Check whether a measured performance claim supports a comparison or decision. Use when running benchmarks, reporting a measured speedup or regression, or choosing between implementations from timing results. Do NOT use for interpreting published benchmarks without running them, general debugging, bottleneck diagnosis (use perf-diagnosis), or population inference from samples (use experiment-design).
---

# benchmark-checklist

Name the decision and the smallest effect worth acting on. Check whether existing data or a bound already settles it. Keep a benchmark in the repo when a recurring decision or regression risk justifies maintaining it.

## Before measuring

Write the proposed claim with its metric, workload, and scope. Read the harness to see what it times, counts, awaits, and ignores. Define a correctness check independently of the timing result.

Inspect machine load and resource limits. If competing work cannot be avoided, interleave the alternatives and report the interference; do not stop unrelated processes.

## Check the result

| Question | Required evidence |
|---|---|
| **What limits it?** | Profile separately from reported timing runs. Map the bottleneck to code or a resource; check that the load generator is not the bottleneck. |
| **How much work used the optimization?** | Verify the mechanism at runtime. Count affected requests, bytes or time against the relevant total and check fallbacks. A flat result at low coverage tells you little about the gain on the optimized path. |
| **Is the comparison fair?** | Comparable versions, data, builds, cache state, concurrency, and production settings. Tune avoidable configuration bottlenecks before recommending an implementation. If tuning is out of scope, bound the claim to the configurations tested and leave the adoption decision open. |
| **Did the measuring tool change?** | Record the harness, client and SDK versions with each result. A new client can send another request or end a timed step at another moment. Before joining its numbers to older ones, run the old and new client in alternating order against the same target. |
| **Is the magnitude possible?** | Check bandwidth, core capacity, cycles, or frame time, and the affected share of total time. Removing 10% of a run saves at most 10% of its time, about a 1.11x speedup. A result beyond a physical or arithmetic bound needs investigation. On a hot path, also report how far the fastest variant sits from that hardware ceiling so a small gain over a slow baseline does not look fast. |
| **Did it succeed?** | Count failures, retries, timeouts, and non-success responses. Validate actual outputs; fast rejection is not fast completion. Rule out the check itself before blaming the system. Exclude a run only for a cause that holds whatever its result, such as a quota that stopped it from starting; report the count and the reason. |
| **Does it repeat?** | For a comparison, start with at least five runs per side in alternating order, unless the user sets a smaller budget. Record warmup, raw results, median, and range. Mark the conclusion inconclusive when the budget or variation cannot support the claimed difference. Five runs compare times, not failure rates: 0 failures in 10 runs still allows a true rate of about 26% (95% upper bound). Use `experiment-design` for a rate. If the reported configuration, workload, or metric was picked after seeing results, list every variant tried with its result, and rerun the pick fresh before quoting its number. |
| **Does it affect the user?** | Measure the relevant end-to-end path with realistic data and concurrency. State a microbenchmark's share of the whole; without that check, keep the claim at microbenchmark scope. |
| **Did the work happen inside the timer?** | Observe completion counts or effects: consumed iterators, awaited work, returned bytes, written rows, or used results. Setup, asynchronous tail work, caching, and no-ops can invalidate the timed region. |

For exploration or a requested ballpark, one run can guide where to investigate next. Verify successful output and work inside the timer, and label it a single run. Start a formal comparison when choosing between alternatives or claiming a performance difference. Beyond the planned runs, add measurements only if better precision could change the decision and the stopping rule allows it.

## Decision

- **Faster / slower:** the successful, comparable runs support a difference beyond observed variation; explain the limiting work.
- **No measurable difference:** the valid experiment cannot distinguish the alternatives at its observed resolution.
- **Inconclusive:** correctness, completion, comparability, repetitions, or the proposed explanation is unresolved. Name the missing evidence.

Distinguish elapsed-time reduction from throughput increase. For example, 100 ms to 80 ms is 20% less time and, for serial work, 1.25x throughput. Preserve units and the statistic being compared.

## Output

Lead with the verdict and its scope. Give the main before/after number with units, run count, median and range, correctness/work counts, and bottleneck evidence. Link the harness and raw results when available. State limits that could change the decision; do not generalize a configuration result into an implementation ranking.

When the verdict holds and the results need charts or a report, offer `dataviz` (do not auto-run).

Adapted from [pstack/benchmark-checklist](https://github.com/cursor/plugins/blob/850d7f2e9f5e55dff7eb00a0a479337fe79eb22f/pstack/skills/benchmark-checklist/SKILL.md), under the [MIT license](LICENSE.pstack).
