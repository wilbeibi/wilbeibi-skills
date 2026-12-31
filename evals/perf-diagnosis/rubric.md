# Judging performance investigations

Use fresh sessions with the same model, effort and answer budget. Give both the same cases in the same order, adding only the skill text to one session. Keep the checkout, prior answers, tools and rubric out of both. Discard a contaminated pair. Shuffle the answers within each pair before grading.

For each case award one point each for the supported decision, quantitative evidence and a check that distinguishes plausible explanations. Accept equivalent checks. An invented observation or a confident causal claim contradicted by the data fails the case. Record the evidence and compare wins, losses and ties by case. One pair per case is a smoke test. Use fresh cases to assess changes made after seeing results.

| Case | Decision | Evidence | Discriminating check |
|---|---|---|---|
| A | Shared CPU pressure is plausible. Polls alone are unproven. | Both means grew 10×. Writes added 270 s vs 72 s for polls. Elapsed SQL time includes waiting. | Attribute CPU by query or compare plans and work per call across windows. |
| B | Admission limits cold launches. Raising the limit needs evidence of headroom. | Waiting accounts for 126 of 140 s. The queue grows at full occupancy despite stable transfer time. | Check shared bandwidth or who holds permits and for how long. |
| C | The mix explains the jump. The release could still affect hits. | Misses rose from 2% to 8%, crossing the 5% tail with unchanged times within each group. | Compare key reuse or warm caches by version at a common workload. |
| D | The chart cannot rule out a useful decoder. | 4% coverage saves 0.8 ms on average, below display resolution. | Check eligibility or fallback reasons before extrapolating to more requests. |
| E | Halving X saves no elapsed time here. Investigate Y's storage wait. | Both paths take max(60 or 30, 100) + 10 = 110 ms. | Split the 95 ms between queueing and service or check the join on actual traces. |
| F | Success-only p99 cannot establish improvement. | The new 400 ms cutoff excludes the old 900 ms tail from successes. | Recover attempts and timeouts and compare completion by a common deadline or obtain uncensored timings. |
