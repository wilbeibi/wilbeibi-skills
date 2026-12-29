---
name: align-me
description: Aligns the agent's reading of a plan or design with what the user intends, by confirming what the agent inferred and asking the user's preference where the choice is theirs, and by logging the unstated choices made while implementing. Use when asked to "align me", "align with me", "grill me", "are we on the same page", "ask me what I want", "keep a list of the decisions you make", when a plan or design rests on two or more unconfirmed guesses about what the user wants, or when state-prototype, stretch, or domain-modeling hands over open decisions. Do NOT use for one quick clarifying question, to test the user's understanding, or to collect comments on a long document (use readback).
---

# align-me

Put the agent and the user on the same picture of the work before it proceeds. The user is the authority on what they want: every question hands them your reading to confirm or correct. The output is an agreed decision list.

If the user only asked for a list of the decisions made along the way, skip the rounds and go to [While implementing](#while-implementing).

## Before the first round

1. Read the request, the plan, its linked docs, and the code. Find every fact yourself, delegating to a fresh-context helper when the harness has one. Never ask the user for a fact you can look up.
2. List every decision the work rests on that you would otherwise settle silently — scope, data model, trust boundary, failure handling, the main build-vs-buy or library choice, down to defaults.
3. Put each decision in exactly one bucket:
   - **Stated:** the user already said it. No question; keep the cite.
   - **Inferred:** you read it into their words, or decided it on their behalf. Ask an intent check.
   - **Open:** undecided, and the user would notice or have to live with the result. Ask a preference.
   - **Yours:** undecided, cheap to reverse, and invisible to the user. No question; list it as a default they can veto.

Keep Inferred plus Open to the few (3–7) that are expensive to reverse or that everything else depends on; move the cheaper ones to Yours.

Done when every decision sits in one bucket and each Inferred one cites the words or code it came from.

## Each round

Open the first round with a two-sentence recap of what we are building and where things stand (especially after a long exploration or gap), followed by the defaults block when Yours is non-empty. Then ask at most three questions, the most consequential first; the rest wait for the next round, and a question that depends on a still-open answer waits until that answer lands.

```md
**Defaults I will take unless you object:** <decision: choice>, one line each.
```

Intent check, for an Inferred decision (every slot REQUIRED):

```md
**Q1. <the decision, in a few words>**
My reading: <what I think you intend>, from <their words, `path:line`, or doc>.
So: <what I built or will build as a result, and what it leaves out>.
Is that what you meant? "yes" confirms it; otherwise tell me what you meant.
```

Preference, for an Open decision (every slot REQUIRED):

```md
**Q2. <the decision, in a few words>**
Context: what it decides, what is true today, and why it matters (explain any file, doc, or issue reference in plain words).
Options:
- **<option named by what it does>**: <what changes in practice and its main cost>.
- **<other option named by what it does>**: <what changes in practice and its main cost>.
Recommend: **<same option name>**, because <why, and what would change my mind>. "yes" accepts it.
```

After the user answers:

- Take the answer as given. On a correction, restate the corrected reading in one line and update every decision that depended on the old one.
- "You pick" or "don't care" is an answer: take your recommendation and record the decision as delegated.
- When their choice has a cost they may not have seen, state it once in one line, then go with their choice.
- When an answer conflicts with the code or an earlier answer, show both with cites and ask which one holds.
- When an answer exposes a new decision, bucket it and queue it.

Done when every Inferred and Open decision is answered, or deferred by the user.

## Finish

1. Stop when no questions remain or the user accepts the remaining recommendations.
2. Summarize as one list, each decision under exactly one heading: **Confirmed** (your reading or recommendation held), **Changed** (the user corrected it or chose otherwise; give before and after), **Delegated** (left to you; say what you picked), **Deferred** (left open; say what it blocks).
3. Record resolved terms and hard-to-reverse decisions with the domain-modeling skill.
4. If the work was not already authorized, wait for the user to confirm the summary before acting.

## While implementing

Keep a running list, in the task notes, of each taste or design decision the user did not state and would notice or have to live with. Log it when you make it, not from memory at the end. If it is expensive to reverse, ask first.

End the final report with the list, the ones most worth overruling first:

```md
- **<decision>**: chose <option>, because <reason>. Also considered: <options actually weighed, and why not; or "none, took the default">. To change it: <what it would take>.
```

If there were none, say so. Done when every logged decision is in the final report.

## Notes

- Reply in the user's language; keep code identifiers as they are. Name options by what they do, never by letters or numbers (no A/B/C), and explain every label (issue numbers, decision ids, acronyms) in plain words on first use.
- Show your reading or recommendation in every question. A question that withholds it reads as a quiz, and a quiz measures the user instead of the plan.
- Ported from [mattpocock/skills](https://github.com/mattpocock/skills) `grilling` (MIT). Adapted: intent checks, veto-able defaults, a required context slot, rounds of at most three, a decision log during implementation, and the user's language.
