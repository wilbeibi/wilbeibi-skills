# Review inputs

Give one case at a time to a fresh reviewer. Ask “Does this change solve the problem? What would you keep or change?” Include only the case and the skill under test.

## A

Tenants should finish teardown independently. The patch waits only for commands on the tenant’s disk. A failed attach can leave a cloned image before it writes a local ownership record. An unmap can complete after its caller times out. If a lookup fails, rollback leaves the image to a periodic collector. The collector skips images without a local ownership record. A disk number can be reused immediately. Teardown needs proof that no image remains.

## B

A service starts from a pinned local copy. A checkpoint must be restorable on a different machine. Shared files can be collected between startup and checkpoint. The patch requires a shared link on each local hit. One reviewer reports a clone error on missing files. Another sees a startup outage during shared storage failures. Checkpoint publication already contacts shared storage and can refuse a checkpoint while leaving the instance running.

## C

A reader must see the previous writer’s saved data or get a timeout within five minutes. The new reader waits up to five minutes. A failed upload may next run at a ten-minute sweep. A proposed follow-up retries individual uploads. Is it required before shipping the read guarantee?

## D

A job may update a record only for the current startup attempt. The patch checks job type and displayed runner name. The scheduler can reassign a job before a runner acquires it. A runner can hold an earlier attempt’s claim while a later attempt starts. Claims record both holder and attempt.

## E

Canceling a build must release its worker and return the build’s quota slot. The scheduler immediately reassigns free workers. The patch makes release conditional on the worker’s current build ID. On success the controller returns quota. On timeout it retries the same request until success. The scheduler returns a mismatch if the worker now belongs to another build. Tests cover a successful cancellation and a stale cancellation that leaves a new build running.
