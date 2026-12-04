#!/usr/bin/env python3
"""Read tla-model run logs and name what the skill could cut.

  scripts/tla_runs.py [runs.jsonl ...]     default: $XDG_STATE_HOME/tla-model/runs.jsonl
  scripts/tla_runs.py --since 2026-12-02   ignore older rows (exercises, pre-tracer logs)

Groups rows by session; a row with no session id (an agent that sets none) falls back to its effort,
the hash of the spec's directory. Rows from the bundled example are left out, and only a session in which
TLC ran (some row names a TLC version) is a real session. A feature counts once per session that used it.
Cut rule: after --min-sessions real sessions, a feature no session used is a candidate to shorten or
move to REFERENCE.md; so is a loop step that at least --min-sessions sessions reported and none marked
`changed`. A step nobody reported is `unreported`, not unused. Gates (tlc.py refusals)
are never candidates: a gate that never fires may still be the reason nothing went wrong; one that fires
often enforces its rule, so SKILL.md prose that only repeats it can go. Rows written before a
field existed count as unknown, not as unused. Step rows are self-reported: a missing row means skipped
or forgotten, so treat step counts as weak evidence; step rows written within a minute of each other
were filled in afterwards, not after each step, and are counted as `together`. Steps 3-5 also show in
the calls themselves (`seen`: lint, or a check whose cfg has a temporal property, is 4; any other check 3;
mutant 5), so for those a missing step row is not a skipped step. Copy logs from sandboxes and other
hosts first.

The time table shows where the seconds went: searches, results served from the cache, searches longer
than a minute, searches the budget or a signal stopped, seconds spent queued behind another search, and
`again`, the searches whose inputs an earlier search in the log already had (time a kept result would
have saved). A search that was killed outright wrote no row, so the table is a floor.
"""
import argparse
import json
import os
import re
from collections import defaultdict
from pathlib import Path

# Rules no log row shows being followed; usage data can never justify cutting them.
SILENT = ["never call a green run a proof", "no uncited guard", "no fairness or CONSTRAINT added to go green",
          "property changes need sign-off", "one change per counterexample round"]


def features(r):
    """Feature names one row shows were used."""
    cmd, v, cfg = r.get("cmd"), r.get("verdict"), r.get("cfg") or {}
    out = {f"cmd:{cmd}"}
    if v in ("vacuity", "survived", "inconclusive", "replace-count", "baseline-not-clean", "invalid", "setup", "budget"):
        out.add(f"gate:{v}")
    if cmd == "mutant" and v == "killed":
        out.add("mutant:killed")
    if cmd == "check" and v == "safety" and cfg.get("invariants") == 1 and re.match(r"(Wit)?No[A-Z]", r.get("fired") or ""):
        out.add("witness? (heuristic)")  # NoX or WitNoX; also matches a real No* invariant alone in a tight cfg
    if cfg.get("disabled"):
        out.add("cfg:disabled line")
    if cfg.get("properties"):
        out.add("cfg:liveness")
    for k in ("constraint", "symmetry"):
        if cfg.get(k):
            out.add(f"cfg:{k}")
    if cfg and not cfg.get("deadlock", True):
        out.add("cfg:deadlock off")
    return out


def derived_step(r):
    """The loop step a call shows, or None: tlc.py records no step on these rows."""
    cmd = r.get("cmd")
    if cmd == "lint":
        return 4
    if cmd == "check":
        return 4 if (r.get("cfg") or {}).get("properties") else 3
    return 5 if cmd == "mutant" else None


def main():
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("logs", nargs="*", default=[state / "tla-model" / "runs.jsonl"])
    p.add_argument("--since", default="", help="ISO date; older rows are ignored")
    p.add_argument("--min-sessions", type=int, default=5)
    a = p.parse_args()

    used, steps, sessions, unknown = defaultdict(set), defaultdict(lambda: defaultdict(set)), set(), 0
    seen, clock, keys, step_at, together = set(), defaultdict(lambda: defaultdict(float)), set(), defaultdict(list), 0
    shown = defaultdict(set)  # step -> sessions whose calls show it
    for log in a.logs:
        for line in Path(log).read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("ts", "") < a.since or r.get("example"):
                continue
            if "session" not in r:
                unknown += 1
                continue
            s = r["session"] or r.get("effort") or "none"
            seen.add(s)
            if r.get("everystate"):
                sessions.add(s)
            if r.get("cmd") == "step":
                steps[r["step"]][r["verdict"]].add(s)
                step_at[s].append(r.get("ts", ""))
                continue
            if (i := derived_step(r)) is not None:
                shown[i].add(s)
            if r.get("cmd") in ("check", "mutant", "trace"):
                t, secs = clock[s], r.get("secs") or 0
                t["cached" if r.get("cached") else "searches"] += 1
                t["secs"] += secs
                t["long"] += secs > 60
                t["stopped"] += r.get("verdict") in ("budget", "interrupted")
                t["queued"] += r.get("waited") or 0
                if r.get("cmd") == "check" and r.get("key") and not r.get("cached"):  # a mutant row keys its baseline
                    t["again"] += r["key"] in keys
                    keys.add(r["key"])
            for f in features(r):
                used[f].add(s)

    # A session where TLC never ran (only step rows, java missing) counts nothing.
    used = {f: ss & sessions for f, ss in used.items()}
    steps = {i: {e: ss & sessions for e, ss in c.items()} for i, c in steps.items()}
    n = len(sessions)
    print(f"sessions: {n} with a TLC run, {len(seen - sessions)} without"
          + (" ('none' groups rows with no session id)" if "none" in sessions else "")
          + (f"; {unknown} rows predate the session field and are skipped" if unknown else ""))
    print("\nfeature                     sessions")
    known = ["cmd:check", "cmd:mutant", "cmd:trace", "cmd:translate", "mutant:killed", "witness? (heuristic)",
             "cfg:liveness", "cfg:disabled line", "cfg:constraint", "cfg:symmetry", "cfg:deadlock off",
             "gate:vacuity", "gate:survived", "gate:inconclusive", "gate:replace-count", "gate:baseline-not-clean"]
    for f in known + sorted(set(used) - set(known)):
        print(f"{f:<28}{len(used.get(f, ()))}/{n}")
    print("\nstep  changed  none  skipped  seen")
    for i in range(1, 9):
        c, calls = steps.get(i, {}), (f"{len(shown[i] & sessions)}" if i in (3, 4, 5) else "")
        if not any(c.values()):
            print(f"{i:<6}{'unreported':<24}{calls}")
            continue
        print(f"{i:<6}{len(c.get('changed', ())):<9}{len(c.get('none', ())):<6}{len(c.get('skipped', ())):<9}{calls}")
    for ts in step_at.values():  # ISO timestamps to the second: same minute prefix or adjacent seconds
        ts.sort()
        together += sum(b[:16] == a[:16] for a, b in zip(ts, ts[1:]))
    if together:
        print(f"{together} step rows were written within a minute of the one before: filled in together, not per step")

    print("\ntime      searches  cached  secs    >60s  stopped  queued  again")
    for s in sorted(sessions):
        t = clock[s]
        print(f"{s:<10}{int(t['searches']):<10}{int(t['cached']):<8}{round(t['secs']):<8}{int(t['long']):<6}"
              f"{int(t['stopped']):<9}{round(t['queued']):<8}{int(t['again'])}")

    if n < a.min_sessions:
        print(f"\nToo few sessions to cut anything ({n} < {a.min_sessions}).")
        return
    reported = {i: set().union(*c.values()) for i, c in steps.items()}
    cut = [f for f in known if not used.get(f) and not f.startswith("gate:")] + [
        f"step {i}" for i in range(1, 9)
        if len(reported.get(i, ())) >= a.min_sessions and not steps[i].get("changed")]
    print("\ncut candidates: " + (", ".join(cut) if cut else "none"))
    print("never cut on usage: " + "; ".join(SILENT))


if __name__ == "__main__":
    main()
