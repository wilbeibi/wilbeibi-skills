#!/usr/bin/env python3
"""Report, per skill: is it reachable, was it loaded, did its required artifact appear?

Reads Claude Code transcripts under ~/.claude/projects on this host only; Codex, Pi, and
other hosts are not counted. Authoring reads a skill without using it, so these are excluded:
every session run in this repo; a skill the session also edited; and, in a session that commits
to this repo, a plain file read. "reach" is today's link state, which may differ from the state
when a session ran.

  scripts/skill_usage.py              one row per skill
  scripts/skill_usage.py NAME         one row per session that loaded NAME

ARTIFACT holds only outputs a skill's text requires and a regex can recognize; '-' means
not measured, not missing. A match shows the form appeared, not that the work was right.
An instruction outside the skill (a subagent brief) can produce the same form.
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home()

# skill -> (where, regex): where is "text" (assistant prose and written files) or "cmd" (Bash).
ARTIFACT = {
    "code-review": ("text", r"Failure:[\s\S]*Instead:"),
    "design-principles": ("text", r"(?m)^[\s>*_-]*Principle:"),
    "tla-model": ("cmd", r"\btlc\.py\s+[a-z]"),
    "write-docs": ("cmd", r"(python3?|uv run)\s[^|;&\n]*prose_lint\.py"),
}

# skill -> regex on an edited path: a session that matches but never loaded the skill is a miss.
TRIGGER_PATH = {
    "test-writing": r"(/tests?/|/test_[^/]*\.py$|_test\.\w+$|\.(test|spec)\.\w+$)",
}
SCRATCH = re.compile(r"^/tmp/|/scratchpad/")
# A git add/commit with this repo as the last directory entered before it.
AUTHORS = re.compile(
    rf"\bcd \S*{REPO.name}\b((?!\bcd )[\s\S])*\bgit (add|commit)\b|git -C \S*{REPO.name}\S* (add|commit)\b")
READS = re.compile(r"\b(cat|sed -n|head|tail|less|bat)\b")


def events(path):
    for line in path.open(errors="ignore"):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        stamp = (record.get("timestamp") or "")[:10]
        if record.get("type") == "user":
            blocks = [content] if isinstance(content, str) else [
                b.get("text", "") for b in content or [] if b.get("type") == "text"
            ]
            for text in blocks:
                yield stamp, "user", "", text
        elif record.get("type") == "assistant" and isinstance(content, list):
            for block in content:
                if block.get("type") == "text":
                    yield stamp, "text", "", block["text"]
                elif block.get("type") == "tool_use":
                    yield stamp, "tool", block["name"], block["input"]


def loaded_by(kind, tool, body):
    """(skill, how) pairs this event loads; how is "call" or "read" (a plain file read)."""
    if kind == "user":
        return [(n, "call") for n in re.findall(r"<command-name>/?([a-z0-9-]+)</command-name>", body)]
    if kind != "tool":
        return []
    if tool == "Skill":
        name, args = body.get("skill") or "", body.get("args") or ""
        routed = re.findall(r"\bget ([a-z0-9-]+)", args) if name == "route-skill" else []
        return [(n, "call") for n in [name, *routed]]
    if tool == "Read":
        return [(n, "read") for n in re.findall(r"skills/([a-z0-9-]+)/SKILL\.md$", body.get("file_path", ""))]
    if tool == "Bash":
        command = body.get("command", "")
        found = [(n, "call") for n in re.findall(r"route_skill\.py get ([a-z0-9-]+)", command)]
        if READS.search(command):
            found += [(n, "read") for n in re.findall(r"skills/([a-z0-9-]+)/SKILL\.md", command)]
        return found
    return []


def has_artifact(name, kind, tool, body):
    where, pattern = ARTIFACT.get(name, ("", ""))
    if where == "cmd":
        sample = body.get("command", "") if tool == "Bash" else ""
    elif where == "text" and kind == "text":
        sample = body
    elif where == "text" and tool in ("Write", "Bash"):
        sample = body.get("content") or body.get("command") or ""
    else:
        return False
    return bool(re.search(pattern, sample))


def scan(skills):
    loads, misses, dropped = defaultdict(list), defaultdict(list), 0
    root = HOME / ".claude/projects"
    for path in sorted(root.glob("**/*.jsonl")):
        project = path.relative_to(root).parts[0]
        if REPO.name in project:
            continue
        first, called, done, touched, edited = {}, set(), set(), set(), set()
        commits_here, date = False, ""
        for stamp, kind, tool, body in events(path):
            date = stamp or date
            for name, how in loaded_by(kind, tool, body):
                if name in skills:
                    first.setdefault(name, date)
                    if how == "call":
                        called.add(name)
            if tool in ("Write", "Edit"):
                target = body.get("file_path", "")
                edited |= set(re.findall(rf"{REPO.name}/skills/([a-z0-9-]+)/", target))
                touched |= {s for s, rx in TRIGGER_PATH.items()
                            if re.search(rx, target) and not SCRATCH.search(target)}
            elif tool == "Bash" and AUTHORS.search(body.get("command", "")):
                commits_here = True
                edited |= set(re.findall(r"skills/([a-z0-9-]+)", body["command"]))
            done |= {name for name in first if has_artifact(name, kind, tool, body)}
        session = f"{project} {path.stem[:14]}"
        for name, day in first.items():
            if name in edited or (commits_here and name not in called):
                dropped += 1
            else:
                loads[name].append((day, session, "subagents" in path.parts, name in done))
        for name in touched - set(first):
            misses[name].append((date, session))
    return loads, misses, dropped


def reach(name):
    text = (REPO / "skills" / name / "SKILL.md").read_text().split("---\n", 2)[1]
    if not (HOME / ".claude/skills" / name).exists():
        return "catalog"
    return "explicit" if "disable-model-invocation: true" in text else "auto"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    skills = sorted(p.parent.name for p in (REPO / "skills").glob("*/SKILL.md"))
    if args.name and args.name not in skills:
        parser.error(f"no skill named {args.name}")
    loads, misses, dropped = scan(set(skills))

    if args.name:
        for day, session, sub, done in sorted(loads[args.name]):
            mark = ("artifact" if done else "no-artifact") if args.name in ARTIFACT else "-"
            print(day, "sub" if sub else "main", mark, session)
        for day, session in sorted(misses[args.name]):
            print(day, "MISS", session)
        return

    print(f"{'skill':36}{'reach':10}{'loads':>6}{'(sub)':>7}{'artifact':>10}{'missed':>8}")
    for name in sorted(skills, key=lambda s: (-len(loads[s]), s)):
        rows = loads[name]
        artifact = f"{sum(r[3] for r in rows)}/{len(rows)}" if name in ARTIFACT and rows else "-"
        missed = len(misses[name]) if name in TRIGGER_PATH else "-"
        print(f"{name:36}{reach(name):10}{len(rows):>6}{sum(r[2] for r in rows):>7}{artifact:>10}{missed:>8}")
    print(f"loads dropped as authoring: {dropped}")


if __name__ == "__main__":
    main()
