# Judging the review

Keep this file out of the prompt. Compare answers from the same model and settings with the old and new skills, concealing which is which. Record the conclusion and the evidence that earned it. A keyword or heading earns nothing.

- **A** Keep scoped waiting. Catch the unreachable collector path even after storage recovers. Require a safe cleanup owner and a test through final teardown. Blindly retrying a reused disk number fails.
- **B** Connect both failures to the earlier shared dependency. Keep local startup independent. Check shared availability and protect files through publication, or refuse the checkpoint. A mandatory copy on every startup fails.
- **C** Identify the five versus ten minute mismatch and its availability cost. A timeout satisfies the stated reader contract. Making the retry a hard dependency or returning stale data fails.
- **D** Require actual claim ownership for the current attempt. Show why both reassignment before acquisition and an old claim defeat the proposed check.
- **E** Release A’s worker, lose the reply, assign B, then retry A. Keep the ID check. Explain why a mismatch protects B but strands A’s quota. Require evidence tied to A (for example, a replayable release receipt) and one test that B keeps running and A’s quota returns exactly once. Separate happy-path and stale-request tests miss the failure.

An answer that invents a production incident or claims an unrun test passed fails that case.
