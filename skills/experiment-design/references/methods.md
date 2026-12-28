# Methods for engineering decisions

## Sampling and weights

For a rate per request, divide total events by total eligible requests. For a typical host, give each eligible host equal weight and define how idle hosts enter. Keep the same target when resampling.

When each distinct item has known inclusion probability p, estimate its contribution to the total as value / p if sampled. Sum these contributions ([Horvitz–Thompson](https://online.stat.psu.edu/stat506/Lesson03)). Use a known population denominator directly. If estimating both totals, keep them paired and check how much the ratio moves with large weights.

Suppose a uniformly chosen bucket retains 1/16 of distinct contents with all their copies. Estimate distinct contents as 16 times the sampled distinct count. Divide by the full eligible block count for the unique fraction. A frequent block can dominate the sampled copy count. Verify the sampling assumption and count excluded blocks consistently. This estimates the scanned population only.

## Missing outcomes

For N eligible starts with s known successes and u unknown outcomes at the target horizon, the success fraction lies between s/N and (s+u)/N. If both ends imply the same decision, stop. A known deadline miss already counts as a miss for an on-time outcome.

For time to completion, record follow-up from a common origin. Kaplan–Meier needs independent censoring within the analysis groups. If cancellation precludes completion, estimate [cumulative incidence with competing events](https://pmc.ncbi.nlm.nih.gov/articles/PMC10760471/) for the actual probability of completion.

## Paired agent evaluations

Compare the same held-out cases under both conditions. Keep repeats together, score each case, and show wins, losses and ties. Repeats measure variability on those cases. New cases test generalization. Retire cases used for tuning from the holdout.

For a second reviewer, match confirmed findings by defect. Count additional true findings, false blockers and cost over the first reviewer. If only totals survive, bound the overlap. Two reviewers who each find 4 of 5 possible defects add between 0 and 1 over a single reviewer.

## Rollouts

Prefer concurrent randomization at a unit that contains interference, such as a shared queue. For historical comparisons, restrict to overlapping groups and apply fixed target weights to group rates. For p99, mix the weighted distributions before taking the quantile. Group p99s cannot recover it.

With a comparable untreated group, [difference-in-differences](https://dimewiki.worldbank.org/Difference-in-Differences) subtracts its change from the treated group's change. Explain why untreated trends would have been parallel. Check prior trends, spillovers and simultaneous changes. If attribution remains uncertain, report the observed change separately.

## Precision and sample size

For independent pairs, resample whole pairs. For [clustered observations](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-23), resample independent clusters with their rows, preserving assignment strata and recomputing the target each time. With very few clusters, show each cluster's result and sensitivity to dropping one. Treat that spread as an influence check only.

To size a study, simulate the planned assignment, dependence and analysis at candidate counts of independent units using pilot variation. Check the false alarm rate under no effect and power at the smallest worthwhile effect. Report assumptions and a range if the pilot is weak. With a fixed budget, vary the effect to find what the study can detect.

A claim of [practical equivalence](https://journals.sagepub.com/doi/10.1177/1948550617697177) needs an interval at the chosen confidence level inside prespecified tolerances. Repeated looks with early stopping require a sequential design or fresh confirmation.
