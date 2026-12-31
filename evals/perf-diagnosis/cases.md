# Performance investigations

Answer each independent case using only its observations. Give the decision, supporting evidence and the next useful check, if any. Keep each answer under 120 words. These are synthetic workloads.

## A

Should we index the polling query to fix this database incident? Polls account for 72 of 90 SQL spans over one second. Across all calls in that window, polls took 80 s in 80,000 calls and writes took 300 s in 1,000 calls. In an equally long healthy window the same call counts took 8 s and 30 s respectively. The database reports a growing queue of runnable workers on all cores. We have no plans or per-query CPU counters.

## B

Why are image launches slow with host CPU at 25%? On the same build, first launches on a host take 140 s and repeats take 12 s. Slow traces spend 126 s waiting for a download permit, then 4 s downloading. Three permits are shared across the site. All three stay occupied while pending requests grow. Download time after admission is unchanged. Should we double the permits?

## C

Did the new parser make requests slower? In each window 10,000 requests completed. Every cache hit took 10 ms and every miss took 200 ms. Before deployment we had 9,800 hits, afterward 9,200. The dashboard reports p95 rising from 10 to 200 ms. The cache key includes the parser version.

## D

Can we rule out the new decoder as an optimization? It is enabled on every worker. In 10,000 serial requests, 400 took the new path. Each request used to take 100 ms, including 30 ms decoding. Those 400 now spend 10 ms decoding. Other work is unchanged. Our mean latency dashboard rounds to the nearest 5 ms and looks flat.

## E

Which task would you optimize to reduce latency? Each request launches two tasks together and waits for both. Task X runs on CPU for 60 ms. Task Y spends 95 ms waiting for storage, then 5 ms on CPU. A final 10 ms CPU step starts after both finish. X dominates the CPU flame graph. There is no contention. A patch halves X's CPU time.

## F

Did the fix work? Yesterday 10,000 calls completed, with p99 at 900 ms and no failures. Today the successful calls have p99 at 300 ms. The client deadline changed from 2 s to 400 ms alongside the release. We have no attempt counts, failure counts or server timings for today. The chart excludes failures.
