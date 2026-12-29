#!/usr/bin/env python3
"""Report, per skill: is it reachable, was it loaded, did its required artifact appear?

Reads local Claude Code (~/.claude/projects), Pi (~/.pi/agent/sessions), and Codex
(~/.codex/sessions) transcripts on this host; remote hosts (e.g. dev VM) are not counted.
Authoring reads a skill without using it, so these are excluded: every session run in this
repo; a skill the session also edited; and, in a session that commits to this repo, a plain
file read. "reach" is today's link state, which may differ from the state when a session ran.

  scripts/skill_usage.py              one row per skill
  scripts/skill_usage.py NAME         one row per session that loaded NAME

ARTIFACT holds only outputs a skill's text requires and a regex can recognize; '-' means
not measured, not missing. A match shows the form appeared, not that the work was right.
Unmeasured skills have no token that every successful run must leave. grok-repo dataflow,
a Hammerspoon module edit, obsidian-search via rg, and verdicts phrased in ordinary words
stay unmeasured on purpose.
An instruction outside the skill (a subagent brief) can produce the same form.
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home()

# Skill or mode -> (where, regex): where is "text" (assistant prose and written files) or "cmd" (Bash).
ARTIFACT = {
    "blog-review": ("text", r"(?m)^[ \t>*-]*Reader:"),
    "code-review": ("text", r"Failure:[\s\S]*Instead:"),
    "design-principles": ("text", r"(?m)^[\s>*_-]*Principle:"),
    "html-lesson": ("cmd", r"lesson\.py\s+(?:init|thread|check|shots|numbers|say|synth|mix|video)\b"),
    "obsidian-capture": ("cmd", r"capture\.py\s+(?:todo|log|learned|diary|fun|reflect|done|annotate|agenda)\b"),
    "paper-search": ("cmd", r"paper_search\.py\b"),
    "readback": ("cmd", r"readback\.py\b"),
    "repo-eval": ("cmd", r"repo_eval\.py\b"),
    "sherlock": ("text", r"\*\*Verdict\*\*"),
    "sketch-concept": ("cmd", r"sketch\.py\b"),
    "statechart": ("cmd", r"(?:^|[^\w.-])statechart\s+\S+\.tla\b"),
    "stretch": ("text", r"(?m)^[ \t]*Target:"),
    "test-writing": ("text", r"\*\*Kept:\*\*"),
    "tla-model": ("cmd", r"\btlc\.py\s+[a-z]"),
    "wilbeibi-mode": ("text", r"(?m)^Playbook:"),
    "write-docs": ("cmd", r"(python3?|uv run)\s[^|;&\n]*prose_lint\.py"),
}
PLAYBOOK_RE = re.compile(r"(?m)^Playbook:[ \t]*([^\s\n]+)")
SKILL_FILE_RE = re.compile(
    r"skills/([a-z0-9-]+)/(?:SKILL|worker)\.md$|skills/(wilbeibi-mode)/playbooks/[a-z0-9-]+\.md$"
)
SKILL_CMD_FILE_RE = re.compile(
    r"skills/([a-z0-9-]+)/(?:SKILL|worker)\.md\b|skills/(wilbeibi-mode)/playbooks/[a-z0-9-]+\.md\b"
)

# skill -> regex on an edited path: a session that matches but never loaded the skill is a miss.
TRIGGER_PATH = {
    "test-writing": r"(/tests?/|/test_[^/]*\.py$|_test\.\w+$|\.(test|spec)\.\w+$)",
}
SCRATCH = re.compile(r"^/tmp/|/scratchpad/")
# A git add/commit with this repo as the last directory entered before it.
AUTHORS = re.compile(
    rf"\bcd \S*{REPO.name}\b((?!\bcd )[\s\S])*\bgit (add|commit)\b|git -C \S*{REPO.name}\S* (add|commit)\b")
READS = re.compile(r"\b(cat|sed -n|head|tail|less|bat)\b")


def _iter_jsonl(path):
    for line in path.open(errors="ignore"):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        yield (record.get("timestamp") or "")[:10], record


def events(path):
    for stamp, record in _iter_jsonl(path):
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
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


def events_pi(path):
    for stamp, record in _iter_jsonl(path):
        msg = record.get("message")
        if not isinstance(msg, dict):
            continue
        role, content = msg.get("role"), msg.get("content")
        if role == "user":
            blocks = [content] if isinstance(content, str) else [
                b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"
            ]
            for text in blocks:
                yield stamp, "user", "", text
        elif role == "assistant" and isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                bt = block.get("type")
                if bt == "text":
                    yield stamp, "text", "", block.get("text", "")
                elif bt == "toolCall":
                    tname = (block.get("name") or "").lower()
                    args = block.get("arguments") or {}
                    if not isinstance(args, dict):
                        continue
                    if tname == "read":
                        yield stamp, "tool", "Read", {"file_path": args.get("path", "")}
                    elif tname == "bash":
                        yield stamp, "tool", "Bash", {"command": args.get("command", "")}
                    elif tname in ("write", "edit"):
                        yield stamp, "tool", "Write", {"file_path": args.get("path", ""), "content": args.get("content", "")}


def events_codex(path):
    for stamp, record in _iter_jsonl(path):
        rtype, payload = record.get("type"), record.get("payload")
        if not isinstance(payload, dict):
            continue
        if rtype == "event_msg" and payload.get("type") == "user_message":
            yield stamp, "user", "", str(payload.get("message") or "")
        elif rtype == "response_item":
            pt = payload.get("type")
            if pt == "message" and payload.get("role") == "assistant":
                for blk in payload.get("content") or []:
                    if isinstance(blk, dict) and blk.get("type") in ("output_text", "text"):
                        yield stamp, "text", "", blk.get("text", "")
            elif pt == "function_call":
                fname = (payload.get("name") or "").lower()
                try:
                    args = json.loads(payload.get("arguments") or "{}")
                except ValueError:
                    args = {}
                if not isinstance(args, dict):
                    continue
                if fname in ("exec_command", "shell_command", "shell"):
                    cmd = args.get("cmd") or args.get("command") or ""
                    if isinstance(cmd, list):
                        cmd = " ".join(str(x) for x in cmd)
                    yield stamp, "tool", "Bash", {"command": str(cmd)}
                elif fname == "read_file":
                    yield stamp, "tool", "Read", {"file_path": str(args.get("path") or args.get("file_path") or "")}


def _skill_matches(rx, text):
    return [a or b for a, b in rx.findall(text)]


def loaded_by(kind, tool, body):
    """(skill, how) pairs this event loads; how is "call" or "read" (a plain file read)."""
    if kind == "user":
        found = [(n, "call") for n in re.findall(r"<command-name>/?([a-z0-9-]+)</command-name>", body)]
        found += [(n, "call") for n in re.findall(r"(?:^|\s)(?:/skill:|\$)([a-z0-9-]+)\b", body)]
        found += [(n, "call") for n in _skill_matches(SKILL_CMD_FILE_RE, body)]
        return found
    if kind != "tool":
        return []
    if tool == "Skill":
        name, args = body.get("skill") or "", body.get("args") or ""
        routed = re.findall(r"\bget ([a-z0-9-]+)", args) if name == "route-skill" else []
        return [(n, "call") for n in [name, *routed]]
    if tool == "Read":
        return [(n, "read") for n in _skill_matches(SKILL_FILE_RE, body.get("file_path", ""))]
    if tool == "Bash":
        command = body.get("command", "")
        found = [(n, "call") for n in re.findall(r"route_skill\.py get ([a-z0-9-]+)", command)]
        if READS.search(command):
            found += [(n, "read") for n in _skill_matches(SKILL_CMD_FILE_RE, command)]
        return found
    return []


# A session can use either the default workflow or the optional mode.
OPTIONAL_MODE = {"write-docs": "blog-review", "tla-model": "statechart"}


def has_artifact(name, kind, tool, body):
    if name in OPTIONAL_MODE and has_artifact(OPTIONAL_MODE[name], kind, tool, body):
        return True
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


def _transcript_sources():
    sources = []
    cl_root = HOME / ".claude/projects"
    if cl_root.exists():
        for path in sorted(cl_root.glob("**/*.jsonl")):
            project = path.relative_to(cl_root).parts[0]
            sources.append(("claude", project, "subagents" in path.parts, path, events))
    for agent, root, glob_pat in (
        ("pi", HOME / ".pi/agent/sessions", "*/*.jsonl"),
        ("codex", HOME / ".codex/sessions", "**/*.jsonl"),
    ):
        if root.exists():
            reader = events_pi if agent == "pi" else events_codex
            for path in sorted(root.glob(glob_pat)):
                sources.append((agent, path.parent.name, False, path, reader))
    return sources


def scan(skills):
    loads, misses, dropped = defaultdict(list), defaultdict(list), 0
    for agent, project, is_sub, path, reader in _transcript_sources():
        if REPO.name in project:
            continue
        first, called, done, touched, edited = {}, set(), set(), set(), set()
        playbooks: list[str] = []
        commits_here, date = False, ""
        for stamp, kind, tool, body in reader(path):
            date = stamp or date
            for name, how in loaded_by(kind, tool, body):
                if name in skills:
                    first.setdefault(name, date)
                    if how == "call":
                        called.add(name)
            if kind == "text" and "wilbeibi-mode" in first:
                playbooks.extend(PLAYBOOK_RE.findall(body))
            if tool in ("Write", "Edit"):
                target = body.get("file_path", "")
                edited |= set(re.findall(rf"{REPO.name}/skills/([a-z0-9-]+)/", target))
                touched |= {s for s, rx in TRIGGER_PATH.items()
                            if re.search(rx, target) and not SCRATCH.search(target)}
            elif tool == "Bash" and AUTHORS.search(body.get("command", "")):
                commits_here = True
                edited |= set(re.findall(r"skills/([a-z0-9-]+)", body["command"]))
            done |= {name for name in first if has_artifact(name, kind, tool, body)}
        prefix = "" if agent == "claude" else f"[{agent}] "
        session = f"{prefix}{project} {path.stem[:14]}"
        kept = {n for n in first if n not in edited and not (commits_here and n not in called)}
        for name, day in first.items():
            if name not in kept:
                dropped += 1
            else:
                extra = ""
                if name == "wilbeibi-mode":
                    pb = ",".join(dict.fromkeys(playbooks)) or "-"
                    leaves = ",".join(sorted(n for n in kept if n != "wilbeibi-mode")) or "none"
                    extra = f" playbook={pb} leaves={leaves}"
                loads[name].append((day, session, is_sub, name in done, extra))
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
        for day, session, sub, done, extra in sorted(loads[args.name]):
            mark = ("artifact" if done else "no-artifact") if args.name in ARTIFACT else "-"
            print(f"{day} {'sub' if sub else 'main'} {mark} {session}{extra}")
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
