#!/usr/bin/env python3
"""Report, per skill: is it reachable, was it loaded, did its required artifact appear?

Reads this host's Claude Code and Pi transcripts directly, and Codex, Antigravity and Grok Build
ones through `catchup`, which must be on PATH. Other agents and remote hosts are not counted.
Claude Code sessions that Codex imported are skipped. A retired skill keeps its own row.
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
import shutil
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home()
# Agents whose sessions are read through `catchup`.
CATCHUP_AGENTS = ("codex", "agy", "grok")

# Skill or mode -> (where, regex): where is "text" (assistant prose and written files) or "cmd" (Bash).
ARTIFACT = {
    "blog-review": ("text", r"(?m)^[ \t>*-]*Reader:"),
    "design-principles": ("text", r"(?m)^[\s>*_-]*Principle:"),
    "html-lesson": ("cmd", r"lesson\.py\s+(?:init|thread|check|shots|numbers|say|synth|mix|video)\b"),
    "obsidian-capture": ("cmd", r"capture\.py\s+(?:todo|log|learned|diary|fun|reflect|done|annotate|agenda)\b"),
    "paper-search": ("cmd", r"paper_search\.py\b"),
    "readback": ("cmd", r"readback\.py\b"),
    "repo-eval": ("cmd", r"repo_eval\.py\b"),
    "sketch-concept": ("cmd", r"sketch\.py\b"),
    "statechart": ("cmd", r"(?:^|[^\w.-])statechart\s+\S+\.tla\b"),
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


def _catchup(agent, *args):
    run = subprocess.run(["catchup", agent, "--all-dirs", *args, "--json"], cwd=HOME, capture_output=True, text=True)
    return json.loads(run.stdout) if run.returncode == 0 else None


def catchup_tool(tool, body):
    """One Codex, Antigravity or Grok Build tool call as the Claude Code calls it amounts to."""
    if isinstance(body, str):  # Codex exec: a script that can run commands and apply patches
        patched = re.findall(r"\*\*\* (?:Add|Update) File: ([^\n\\]+)", body)
        return [("Bash", {"command": body})] + [("Write", {"file_path": f, "content": body}) for f in patched]
    if not isinstance(body, dict):
        return []
    if tool == "run_command":
        return [("Bash", {"command": str(body.get("CommandLine") or "")})]
    # Antigravity names the file "Path". Grok Build uses "path" (Read, Write, StrReplace) or "target_file" (read_file).
    path = str(body.get("Path") or body.get("path") or body.get("target_file") or "")
    if tool in ("read_file", "Read"):
        return [("Read", {"file_path": path})]
    if tool in ("write_file", "edit_file", "Write", "StrReplace"):
        content = body.get("Content") or body.get("Replacement") or body.get("contents") or body.get("new_string") or ""
        return [("Write", {"file_path": path, "content": str(content)})]
    command = body.get("cmd") or body.get("command") or ""
    return [("Bash", {"command": " ".join(map(str, command)) if isinstance(command, list) else str(command)})]


def events_catchup(entries, day=""):
    """`day` dates an entry that carries no time; some Grok Build sessions have none."""
    for entry in entries:
        stamp, text = (entry.get("time") or day)[:10], entry.get("text") or ""
        if entry["kind"] == "message":
            yield stamp, "user" if entry.get("role") == "user" else "text", "", text
        elif entry["kind"] == "tool_call":
            for tool, body in catchup_tool(entry.get("tool"), entry.get("input")):
                yield stamp, "tool", tool, body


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


def _imported_threads():
    path = HOME / ".codex/external_agent_session_imports.json"
    return {r["imported_thread_id"] for r in json.loads(path.read_text())["records"]} if path.exists() else set()


def _catchup_sources():
    if not shutil.which("catchup"):
        print("catchup is not on PATH: Codex, Antigravity and Grok Build are not counted", file=sys.stderr)
        return
    skip = _imported_threads()
    for agent in CATCHUP_AGENTS:
        found = _catchup(agent, "--list", "-n", "100000")
        if not found:
            why = "could not list" if found is None else "listed no"
            print(f"{agent}: catchup {why} sessions, so this agent is not counted", file=sys.stderr)
            continue
        listed = [s for s in found if s["session_id"] not in skip]
        with ThreadPoolExecutor(8) as pool:
            read = pool.map(lambda s: _catchup(agent, "--id", s["session_id"], "--show", "tools"), listed)
            failed = 0
            for session, found in zip(listed, read):
                if found is None:
                    failed += 1
                    continue
                project = (session.get("cwd") or "").replace("/", "-")
                day = str(session.get("updated_at") or "")
                yield agent, project, False, session["session_id"], events_catchup(found["entries"], day)
        if failed:
            print(f"{agent}: catchup could not read {failed} of {len(listed)} sessions", file=sys.stderr)


def _transcript_sources():
    """(agent, project, is_sub, session id, events) for each session on this host."""
    cl_root, pi_root = HOME / ".claude/projects", HOME / ".pi/agent/sessions"
    for path in sorted(cl_root.glob("**/*.jsonl")):
        yield "claude", path.relative_to(cl_root).parts[0], "subagents" in path.parts, path.stem, events(path)
    for path in sorted(pi_root.glob("**/*.jsonl")):
        parts = path.relative_to(pi_root).parts
        yield "pi", parts[0], len(parts) > 2, path.stem, events_pi(path)
    yield from _catchup_sources()


def retired_skills():
    """Names that had a SKILL.md in this repo's history and no longer do."""
    log = subprocess.run(["git", "-C", str(REPO), "log", "--no-renames", "--diff-filter=D", "--name-only", "--format=",
                          "--", "skills/*/SKILL.md"], capture_output=True, text=True).stdout
    names = set(re.findall(r"^skills/([a-z0-9-]+)/SKILL\.md$", log, re.M))
    return {n for n in names if not (REPO / "skills" / n / "SKILL.md").exists()}


def scan(skills):
    loads, misses, dropped = defaultdict(list), defaultdict(list), 0
    for agent, project, is_sub, sid, stream in _transcript_sources():
        if REPO.name in project:
            continue
        first, called, done, touched, edited = {}, set(), set(), set(), set()
        playbooks: list[str] = []
        commits_here, date = False, ""
        for stamp, kind, tool, body in stream:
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
        session = f"{prefix}{project} {sid[:36 if agent == 'codex' else 14]}"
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
    if not (REPO / "skills" / name).exists():
        return "retired"
    text = (REPO / "skills" / name / "SKILL.md").read_text().split("---\n", 2)[1]
    if not (HOME / ".claude/skills" / name).exists():
        return "catalog"
    return "explicit" if "disable-model-invocation: true" in text else "auto"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    skills = sorted(p.parent.name for p in (REPO / "skills").glob("*/SKILL.md"))
    retired = retired_skills()
    if args.name and args.name not in {*skills, *retired}:
        parser.error(f"no skill named {args.name}")
    loads, misses, dropped = scan({*skills, *retired})

    if args.name:
        for day, session, sub, done, extra in sorted(loads[args.name]):
            mark = ("artifact" if done else "no-artifact") if args.name in ARTIFACT else "-"
            print(f"{day} {'sub' if sub else 'main'} {mark} {session}{extra}")
        for day, session in sorted(misses[args.name]):
            print(day, "MISS", session)
        return

    print(f"{'skill':36}{'reach':10}{'loads':>6}{'(sub)':>7}{'artifact':>10}{'missed':>8}")
    for name in sorted({*skills, *(retired & loads.keys())}, key=lambda s: (-len(loads[s]), s)):
        rows = loads[name]
        artifact = f"{sum(r[3] for r in rows)}/{len(rows)}" if name in ARTIFACT and rows else "-"
        missed = len(misses[name]) if name in TRIGGER_PATH else "-"
        print(f"{name:36}{reach(name):10}{len(rows):>6}{sum(r[2] for r in rows):>7}{artifact:>10}{missed:>8}")
    print(f"loads dropped as authoring: {dropped}")


if __name__ == "__main__":
    main()
