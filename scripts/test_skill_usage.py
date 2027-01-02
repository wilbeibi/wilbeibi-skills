#!/usr/bin/env python3
"""Unit checks for skill_usage.ARTIFACT and loaded_by. Does not read host transcripts."""

import sys
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skill_usage as usage


def main():
    checks = [
        ("wilbeibi-mode", "text", "", "Playbook: understand\nLoaded: grok-repo", True),
        ("blog-review", "text", "", "  Reader: stops", True),
        ("statechart", "tool", "Bash", {"command": "scripts/statechart Spec.tla --out /tmp/out"}, True),
        ("statechart", "tool", "Bash", {"command": "echo statechart is a skill"}, False),
        ("html-lesson", "tool", "Bash", {"command": "python3 scripts/lesson.py check lessons/raft"}, True),
        ("html-lesson", "tool", "Bash", {"command": "python3 scripts/lesson.py dance lessons/raft"}, False),
        ("paper-search", "tool", "Bash", {"command": "python3 scripts/paper_search.py 'wal'"}, True),
        ("write-docs", "tool", "Bash", {"command": "python3 scripts/prose_lint.py --mode strict README.md"}, True),
        ("tla-model", "tool", "Bash", {"command": "python3 scripts/tlc.py check Spec.tla"}, True),
        ("write-docs", "text", "", "  Reader: stops", True),
        ("tla-model", "tool", "Bash", {"command": "scripts/statechart Spec.tla --out /tmp/out"}, True),
        ("missing", "text", "", "Playbook: understand", False),
    ]
    failed = 0
    for name, kind, tool, body, want in checks:
        got = usage.has_artifact(name, kind, tool, body)
        if got != want:
            failed += 1
            print(f"fail artifact {name!r} kind={kind!r} got={got} want={want}")

    load_checks = [
        ("tool", "Read", {"file_path": "/x/skills/wilbeibi-mode/worker.md"}, [("wilbeibi-mode", "read")]),
        ("tool", "Read", {"file_path": "/x/skills/wilbeibi-mode/playbooks/design.md"}, [("wilbeibi-mode", "read")]),
        ("user", "", "Read /x/skills/wilbeibi-mode/worker.md before anything else.", [("wilbeibi-mode", "call")]),
        ("user", "", "/skill:wilbeibi-mode review PR 1", [("wilbeibi-mode", "call")]),
        ("user", "", "$wilbeibi-mode design this", [("wilbeibi-mode", "call")]),
    ]
    # Calls as `catchup --show tools --json` prints them for Codex and Antigravity.
    catchup_checks = [
        ("exec", 'await tools.exec_command({cmd:"cat /x/skills/grok-repo/SKILL.md"})', [("grok-repo", "read")]),
        ("exec_command", {"cmd": "sed -n 1,80p /x/skills/grok-repo/SKILL.md"}, [("grok-repo", "read")]),
        ("read_file", {"Path": "/x/skills/readback/SKILL.md"}, [("readback", "read")]),
        ("run_command", {"CommandLine": "python3 route_skill.py get dataviz"}, [("dataviz", "call")]),
        ("wait_agent", {"timeout_ms": 1000}, []),
        # Grok Build, as catchup printed its calls on 2027-01-01. Its Shell calls need no row: "command" already maps.
        ("Read", {"path": "/x/skills/grok-repo/SKILL.md", "limit": 80}, [("grok-repo", "read")]),
        ("read_file", {"target_file": "/x/skills/readback/SKILL.md"}, [("readback", "read")]),
    ]
    for tool, body, want in catchup_checks:
        entry = {"kind": "tool_call", "tool": tool, "input": body}
        got = [hit for _, kind, name, args in usage.events_catchup([entry]) for hit in usage.loaded_by(kind, name, args)]
        if got != want:
            failed += 1
            print(f"fail catchup {tool!r} got={got} want={want}")
    patch = {"kind": "tool_call", "tool": "exec", "input": "*** Update File: /x/tests/a_test.go\n@@"}
    edited = [args.get("file_path") for _, _, name, args in usage.events_catchup([patch]) if name == "Write"]
    if edited != ["/x/tests/a_test.go"]:
        failed += 1
        print(f"fail catchup patch got={edited}")
    # A Grok Build edit must surface as a Write of that file: `missed` and the authoring exclusion read it.
    grok_edits = [
        ("StrReplace", {"path": "/x/tests/a_test.go", "old_string": "a", "new_string": "b"}),
        ("Write", {"path": "/x/tests/a_test.go", "contents": "package a"}),
    ]
    for tool, body in grok_edits:
        entry = {"kind": "tool_call", "tool": tool, "input": body}
        edited = [args.get("file_path") for _, _, name, args in usage.events_catchup([entry]) if name == "Write"]
        if edited != ["/x/tests/a_test.go"]:
            failed += 1
            print(f"fail catchup edit {tool!r} got={edited}")

    # Every agent read through catchup must reach the scan. Grok Build was left out until 2027-01.
    # A session whose entries carry no time (some Grok Build ones) takes the day catchup lists for it:
    # a load with no day falls out of every date window.
    def listed(agent, *args):
        if "--list" in args:
            return [{"session_id": "s1", "cwd": "/x", "updated_at": "2026-12-04T05:06:07Z"}]
        return {"entries": [{"kind": "tool_call", "tool": "Read", "input": {"path": "/x/skills/grok-repo/SKILL.md"}}]}

    with mock.patch.object(usage, "_catchup", side_effect=listed), mock.patch.object(usage.shutil, "which"), \
            mock.patch.object(usage, "_imported_threads", return_value=set()):
        sources = [(agent, [stamp for stamp, *_ in events]) for agent, _, _, _, events in usage._catchup_sources()]
    read = sorted(agent for agent, _ in sources)
    if read != ["agy", "codex", "grok"]:
        failed += 1
        print(f"fail catchup agents got={read}")
    days = sorted({stamp for _, stamps in sources for stamp in stamps})
    if days != ["2026-12-04"]:
        failed += 1
        print(f"fail catchup undated session got={days} want=['2026-12-04']")

    # An agent catchup cannot list must be reported, not counted as zero loads.
    for listing, want in [(None, "could not list"), ([], "listed no")]:
        with mock.patch.object(usage, "_catchup", return_value=listing), mock.patch.object(usage.shutil, "which"), \
                mock.patch.object(usage, "_imported_threads", return_value=set()), redirect_stderr(StringIO()) as err:
            sessions = list(usage._catchup_sources())
        if sessions or err.getvalue().count(want) != len(usage.CATCHUP_AGENTS):
            failed += 1
            print(f"fail unlisted {listing!r} got={err.getvalue()!r}")

    for kind, tool, body, want in load_checks:
        got = usage.loaded_by(kind, tool, body)
        if got != want:
            failed += 1
            print(f"fail loaded_by {kind!r} {tool!r} got={got} want={want}")

    if failed:
        print(f"{failed} checks failed")
        return 1
    print(f"{len(checks) + len(load_checks) + len(catchup_checks) + len(grok_edits) + 5} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
