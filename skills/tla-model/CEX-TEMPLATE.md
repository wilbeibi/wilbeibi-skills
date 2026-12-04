# CEX-<NNN>: <property> violated in <cfg>

- Property: <name> (Req R<n>)
- cfg / bounds: <file>, <constants>
- Trace length: <k> states; liveness: stem <a> + loop <b>

## First bad state
Step <i>, action `<Action>(<args>)`. Variables that changed and why that is wrong:
- `x`: 4 → 3 (should never decrease)

## Reachable in the real system?
Map every step to a code event (by symbol: `path::Function`) and a fault the brief allows.
If any step needs a behavior the code or environment cannot produce, the model is too permissive: the class is spec or assumption, not design.
First search this path, and the git history of its files, for a lock, CAS, version or etag check, or lease that the model lacks. Specs derived from code often leave these out, and a missing one makes the class spec.
Then list, for each fact the first bad step reads or its guard trusts, every code path that writes or contributes to it, found by searching the type or field, not the function in hand. A writer or source the model lacks makes the class mapping; until the list is filled, pick no class.

## Class (pick one)
- [ ] design: the real system can do this; the code or protocol must change
- [ ] spec: the model allows behavior the code cannot produce
- [ ] property: the requirement is stated wrongly (needs user sign-off)
- [ ] config/bounds: constants, constraint, or cfg wiring
- [ ] mapping: event→action or refinement mapping is wrong
- [ ] fairness/assumption: a missing or unjustified environment guarantee

## Change for this round (REQUIRED: exactly one)
Target: model | property | cfg. The edit, and why it removes the cause rather than hiding the symptom.

## Regression
- [ ] This trace replayed and no longer reproduces
- [ ] Fast tier rerun (the deep tier reruns before the report)
- [ ] Mutants for the affected property still KILLED
- [ ] Design class: test, fault injection, or issue created → <link>
