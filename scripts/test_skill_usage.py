#!/usr/bin/env python3
"""Unit checks for skill_usage.ARTIFACT and loaded_by. Does not read host transcripts."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skill_usage as usage


def main():
    checks = [
        ("code-review", "text", "", "Failure: empty input → crash\n  Instead: reject it", True),
        ("code-review", "text", "", "Failure: empty input → crash", False),
        ("stretch", "text", "", "Target:     delete half the code", True),
        ("stretch", "text", "", "The target is smaller code.", False),
        ("wilbeibi-mode", "text", "", "Playbook: understand\nLoaded: grok-repo", True),
        ("test-writing", "text", "", "- **Kept:** the parser rejects a blank name", True),
        ("blog-review", "text", "", "  Reader: stops", True),
        ("sherlock", "text", "", "- **Verdict** — probable, one strong source", True),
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
    for kind, tool, body, want in load_checks:
        got = usage.loaded_by(kind, tool, body)
        if got != want:
            failed += 1
            print(f"fail loaded_by {kind!r} {tool!r} got={got} want={want}")

    if failed:
        print(f"{failed} checks failed")
        return 1
    print(f"{len(checks) + len(load_checks)} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
