---
name: perf-diagnosis
description: Locates performance bottlenecks and explains regressions. Use when investigating slow requests, rising p99, stalled throughput, resource saturation, or optimization opportunities in traces, profiles and flame graphs. Do NOT use for validating benchmark comparisons (use benchmark-checklist) or estimating a rollout's causal effect (use experiment-design).
---

# Performance diagnosis

Start from the user-visible symptom or cost target. Keep investigation read-only unless asked to change the system.

## Establish what changed

- Pin down the metric, unit, denominator, affected workload and time window. Compare against a healthy window or unaffected peers under similar load. For a single snapshot, limit conclusions to that snapshot.
- Check what the data drops. Reconcile attempts, completions, retries, cancellations and timeouts. A tighter deadline can improve successful-request p99 while fewer callers finish.
- Split on a plausible difference such as route, version, host or cache state. Compare rates and durations within groups and check whether their proportions changed. Recompute tail percentiles from observations or compatible histogram buckets. Never average percentiles.

## Account for the symptom

Choose the evidence that matches the target.

| Target | What to measure |
|---|---|
| Latency | Follow affected requests through the critical path. Separate execution, queueing, dependency waits and retries. Count overlapping work once. At a join, shortening a branch helps only while it delays the join. |
| Throughput | Compare arrivals, admissions and successful completions per second. Find where backlog grows. Check the load source and limits shared across workers. |
| Resource cost | Normalize resource use by completed work. Separate more calls from more cost per call. For cumulative time compare call count × mean duration across windows, including fast calls. Time spent waiting still counts toward elapsed time. |

For a profile, identify the sampled event, process, interval and missing frames. Match it to the affected workload. A CPU flame graph can rank CPU consumers but cannot measure blocked time. Check callers before assigning a shared frame's cost. Avoid adding inclusive costs along one stack.

For each implicated resource, check utilization against effective capacity, saturation (queues, throttling or stalls) and errors. Inspect the scope that enforces the limit. Spare host CPU can coexist with a busy core, exhausted pool or shared quota. On hot paths and scale bottlenecks, compute the hardware ceiling in bandwidth, cycles, cores, or frame time. Compare observed work against that ceiling, not only against a prior baseline. A path that never regressed can still sit far below machine limits.

## Test the explanation

1. State what the leading explanation and its strongest alternative predict differently. Check the cheapest observation that separates them. A busy resource matters if its pressure tracks the affected work and can account for the change.
2. Prefer existing telemetry. If new profiling is needed, scope it to the relevant workload and interval. Check collection overhead, interference with active tracing and sensitive data exposure. When access or coverage is missing, identify the blind spot and the smallest useful measurement.
3. Bound the gain in the target's units. Estimate how much work actually takes the proposed path and how much of its cost can disappear. Keep CPU savings separate from elapsed time. Rank opportunities by plausible impact and trade-offs. Stop when another measurement would leave the decision unchanged.

## When optimizing a hot path

Apply only when asked to change the system. Fix the limiting work at its root cause before adding a cache, higher timeout, or cap to hide slow code. Keep safety bounds on unbounded external input distinct from slow-path workarounds. Never stop at the first working speedup. Iterate against the hardware ceiling until measured work approaches it or a clear target or trade-off stops you.

## Report

Lead with the bottleneck or the narrowest supported conclusion. Give the numbers and source, the strongest remaining alternative, and the next check with the result that would change the decision. Label estimates and unobserved layers. Use `benchmark-checklist` for a measured speedup claim and `experiment-design` for attribution to a rollout.
