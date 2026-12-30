---
name: wilbeibi-mode
description: Routes one task through a single wilbeibi-skills playbook and loads the skill that playbook names. Use when the user says wilbeibi-mode, /wilbeibi-mode, or asks to work in this catalog's style. Do NOT use to discover or explain a skill (use route-skill), or when the user already named the skill to run.
disable-model-invocation: true
---

# wilbeibi-mode

Match the task to one playbook. Copy its steps into the checklist you are already using, before other work. Load a skill only when a step names it. Read that skill completely.

Playbooks live in [playbooks/](playbooks/). A leaf skill lives at `../<name>/SKILL.md` from this file. Put this file's absolute path in every prompt you give another agent. The first line of that prompt is `Read <path>/worker.md before anything else.`

## Playbooks

| Task | Playbook |
|---|---|
| How a repo, flow, or change works | [understand](playbooks/understand.md) |
| Implement a change or simplify your own patch | [implement](playbooks/implement.md) |
| A diff, a package, or adversarial verification | [review](playbooks/review.md) |
| New state, a lifecycle, a lock, or a name doing two jobs | [design](playbooks/design.md) |
| A chart, illustration, statechart, lesson, or page for a person | [explain](playbooks/explain.md) |
| Write, edit, or audit skills | [authoring-a-skill](playbooks/authoring-a-skill.md) |
| The same agent mistake a second time | [guardrail](playbooks/guardrail.md) |
| Project documentation or a technical blog draft | [docs](playbooks/docs.md) |
| A long or unattended run | [long-run](playbooks/long-run.md) |

No row fits. Say so, then do the task with skills already loaded. Do not invent a skill.

## Reply

```
Playbook: <name>
Loaded: <skill names, or none>
```

A skill name with no step that needed it was not applied. Name the decision each loaded skill changed.
