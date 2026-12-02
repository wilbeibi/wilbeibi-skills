#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Run TLC and report results, coverage, and vacuity signals; check mutants and implementation traces.

  tlc.py fetch                              download tla2tools.jar into the cache
  tlc.py translate Spec.tla                 translate PlusCal in place (pcal.trans)
  tlc.py check Spec.tla [-c Model.cfg]      model-check; print summary, trace, dead actions
  tlc.py mutant Spec.tla -c Model.cfg --replace OLD NEW --expect Mutex|deadlock|<Property>
      OLD must occur once across the modules Spec.tla loads, so an MC wrapper can mutate its
      base module. The unmutated copy must be clean on the cfg first; the mutant then runs with the
      expected check alone, so the cfg must check it (deadlock: no CHECK_DEADLOCK FALSE).
  tlc.py step 3 changed|none|skipped        record what a loop step of SKILL.md did
  tlc.py trace Spec.tla -c Model.cfg run.jsonl
      Check that a logged run is a behavior of the spec. One JSON object per line: the first has
      `state` (the initial state), each later one `action`, optional `params` (a list), and
      optional `state` after the step. `state` keys are TLA+ expressions ("lock", "status[c1]").
      Other keys are ignored. Only the cfg's CONSTANTS are used.

Each run appends one metadata line to $XDG_STATE_HOME/tla-model/runs.jsonl (default
~/.local/state/tla-model): time, subcommand, verdict, exit, TLC version, distinct states, the property
that fired, seconds; the cfg's shape (check counts and feature switches, no names); whether the spec is
the bundled example; and an 8-hex hash of $TLA_MODEL_SESSION or $CLAUDE_CODE_SESSION_ID that groups one
session's runs. That property name is the only spec text; no paths, messages, or --replace strings.
The file grows until deleted.

A cfg that switches features off names their actions on a `\\* disabled: Crash, Requeue` line;
check then accepts them as unfired and flags any of them that fires or does not exist.

Exit: 0 clean (check), killed (mutant), or conforms (trace); 1 violation, survived, or does not conform;
2 vacuity or inconclusive result; 3 setup, parse, or TLC error, or a failing baseline.
"""
import argparse
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

# The v1.8.0 pre-release, which upstream rebuilds in place. releases/latest skips pre-releases and
# serves v1.7.4 (2024-08), which rejects ALIAS in a cfg. The jar moves, so check prints its version.
JAR_URL = "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "tla-model"
MSG = re.compile(r"@!@!@STARTMSG (\d+):(\d) @!@!@\n(.*?)@!@!@ENDMSG \1 @!@!@", re.S)
COVER = re.compile(r"^<(\w+) line (\d+).*?>: (\d+):(\d+)$")
STATS = re.compile(r"([\d,]+) states generated, ([\d,]+) distinct states found, ([\d,]+) states left")
DEPTH = re.compile(r"depth of the complete state graph search is (\d+)")
CFG_KEYWORDS = r"\b(?:SPECIFICATION|INIT|NEXT|CONSTANTS?|INVARIANTS?|PROPERTY|PROPERTIES|CONSTRAINTS?|" \
               r"ACTION_CONSTRAINTS?|SYMMETRY|VIEW|CHECK_DEADLOCK|POSTCONDITION|ALIAS)\b"
# The run record main() appends; subcommands fill it from closed values only, never spec text or paths.
RUN = {}
# Tested with TLC 2.19 (-tool message codes). Exit codes 11/12/13/150 observed; 10 from TLC docs.
# Messages are parsed first; exit codes are the fallback.
EXIT_KIND = {10: "assumption", 11: "deadlock", 12: "safety", 13: "liveness", 150: "parse"}


def die(msg):
    RUN.setdefault("verdict", "setup")
    print(msg, file=sys.stderr)
    sys.exit(3)


@functools.cache
def java_bin():
    # Run each candidate: macOS ships /usr/bin/java as a stub that exists but fails without a JRE.
    for cand in (os.environ.get("JAVA"),
                 os.environ.get("JAVA_HOME") and str(Path(os.environ["JAVA_HOME"]) / "bin" / "java"),
                 shutil.which("java")):
        if cand and Path(cand).exists() and subprocess.run([cand, "-version"], capture_output=True).returncode == 0:
            return cand
    die("java not found: install a JRE 11+ (Arch: jre-openjdk-headless; macOS: brew install openjdk, "
        "which is keg-only, so also set JAVA=/opt/homebrew/opt/openjdk/bin/java) or set JAVA / JAVA_HOME")


def jar_path():
    env = os.environ.get("TLA2TOOLS_JAR")
    if env:
        if not Path(env).is_file():
            die(f"TLA2TOOLS_JAR={env} does not exist")
        return env
    cached = CACHE / "tla2tools.jar"
    if cached.is_file():
        return str(cached)
    die(f"tla2tools.jar not found: run `{sys.argv[0]} fetch` or set TLA2TOOLS_JAR")


def fetch():
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / "tla2tools.jar.part"
    with urllib.request.urlopen(JAR_URL, timeout=60) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(CACHE / "tla2tools.jar")
    print(CACHE / "tla2tools.jar")


def translate(spec):
    spec = Path(spec).resolve()
    proc = subprocess.run([java_bin(), "-cp", jar_path(), "pcal.trans", "-nocfg", spec.name],
                          cwd=spec.parent, capture_output=True, text=True)
    print((proc.stdout + proc.stderr).strip())
    sys.exit(0 if proc.returncode == 0 else 3)


def cfg_text(cfg):
    """A TLC config without its comments."""
    text = re.sub(r"\\\*.*", "", Path(cfg).read_text())
    return re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)


def cfg_section(cfg, *names):
    """Tokens listed under the given keywords in a TLC config."""
    found, current = [], None
    for tok in re.split(r"\s+", cfg_text(cfg)):
        if not tok:
            continue
        if re.fullmatch(CFG_KEYWORDS, tok):
            current = tok
        elif current in names:
            found.append(tok)
    return found


def only_check(cfg, exp):
    """The cfg with exp as its only check, so whatever stops the mutant run is exp. exp must be a check the
    cfg already makes: the baseline passed only those, and a kill on anything else proves nothing."""
    if exp == "deadlock":
        if "FALSE" in cfg_section(cfg, "CHECK_DEADLOCK"):
            die(f"--expect deadlock, but {cfg.name} sets CHECK_DEADLOCK FALSE, so the baseline never checked it")
        check = "CHECK_DEADLOCK TRUE"
    elif exp in cfg_section(cfg, "INVARIANT", "INVARIANTS"):
        check = f"INVARIANT {exp}\nCHECK_DEADLOCK FALSE"
    elif exp in cfg_section(cfg, "PROPERTY", "PROPERTIES"):
        check = f"PROPERTY {exp}\nCHECK_DEADLOCK FALSE"
    else:
        die(f"--expect {exp}: {cfg.name} lists no INVARIANT or PROPERTY {exp}, so the baseline never checked it")
    checks = rf"\b(?:INVARIANTS?|PROPERTY|PROPERTIES|CHECK_DEADLOCK|POSTCONDITION)\b.*?(?={CFG_KEYWORDS}|\Z)"
    return re.sub(checks, "", cfg_text(cfg), flags=re.S).strip() + "\n" + check + "\n"


def cfg_disabled(cfg):
    """Actions a cfg switches off on purpose, from `\\* disabled: Crash, Requeue` comment lines."""
    lines = re.findall(r"^\s*\\\*\s*disabled:(.*)$", Path(cfg).read_text(), re.M)
    return {n for line in lines for n in re.split(r"[\s,]+", line) if n}


def cfg_shape(cfg):
    """Which checks and features a cfg uses, as counts and switches: never a name."""
    return {"invariants": len(cfg_section(cfg, "INVARIANT", "INVARIANTS")),
            "properties": len(cfg_section(cfg, "PROPERTY", "PROPERTIES")),
            "deadlock": "FALSE" not in cfg_section(cfg, "CHECK_DEADLOCK"),
            "constraint": bool(cfg_section(cfg, "CONSTRAINT", "CONSTRAINTS", "ACTION_CONSTRAINT", "ACTION_CONSTRAINTS")),
            "symmetry": bool(cfg_section(cfg, "SYMMETRY")),
            "disabled": len(cfg_disabled(cfg))}


def run_tlc(spec, cfg, workers, extra):
    spec = Path(spec).resolve()
    cfg = Path(cfg).resolve() if cfg else spec.with_suffix(".cfg")
    if not cfg.is_file():
        die(f"config not found: {cfg}")
    RUN.setdefault("cfg", cfg_shape(cfg))  # the first run's cfg: a mutant's baseline, not its one-check copy
    with tempfile.TemporaryDirectory(prefix="tlc-meta-") as meta:
        cmd = [java_bin(), "-XX:+UseParallelGC", "-cp", jar_path(), "tlc2.TLC", "-tool",
               "-coverage", "1", "-workers", workers, "-metadir", meta,
               "-config", str(cfg), *extra, spec.name]
        proc = subprocess.run(cmd, cwd=spec.parent, capture_output=True, text=True)
    return parse(proc.stdout + proc.stderr, proc.returncode), cfg


def parse(out, code):
    msgs = [(int(c), int(sev), body.strip()) for c, sev, body in MSG.findall(out)]
    r = {"exit": code, "kind": None, "violated": None, "errors": [], "trace": [], "simulated": False, "version": None,
         "coverage": {}, "generated": None, "distinct": None, "left": None, "depth": None,
         "modules": {Path(p).name for p in re.findall(r"^Parsing file (.+\.tla)$", out, re.M)}}
    codes = {c for c, _, _ in msgs}
    for c, sev, body in msgs:
        if c == 2772:  # per-action coverage: <Action line N ...>: distinct:total
            m = COVER.match(body)
            if m:  # TLC repeats the report every -coverage interval; the last one is final
                r["coverage"][(m[1], int(m[2]))] = (int(m[3]), int(m[4]))
        elif c in (2217, 2218):
            r["trace"].append(body)
        elif c in (2199, 2200):
            m = STATS.search(body)
            if m:
                r["generated"], r["distinct"], r["left"] = (int(x.replace(",", "")) for x in m.groups())
        elif c == 2262:  # "TLC2 Version 2026.11.26.020825 (rev: 1138302)"
            r["version"] = body.removeprefix("TLC2 Version ")
        elif c == 2194:
            m = DEPTH.search(body)
            r["depth"] = int(m[1]) if m else None
        elif sev == 1:
            r["errors"].append(body)
            m = re.match(r"(?:Invariant|Action property) (\S+) is violated", body)
            if m:
                r["kind"], r["violated"] = "safety", m[1]
            elif body.startswith("Deadlock reached"):
                r["kind"] = "deadlock"
            elif body.startswith("Temporal properties were violated"):
                r["kind"] = "liveness"
    if r["kind"] is None and code:
        r["kind"] = EXIT_KIND.get(code, "error")
        if code == 150 or not r["errors"]:  # SANY parse errors print outside tool messages
            r["errors"].append("\n".join(l for l in out.splitlines()
                                         if l and not l.startswith(("@!@!@", "Parsing file", "Semantic processing")))[-3000:])
    elif r["kind"] is None and 2193 not in codes:  # 2193: "Model checking completed. No error has been found."
        if 2209 in codes and 2186 in codes:  # -simulate: progress and "Finished", but no verdict
            r["simulated"] = True
        else:
            r["kind"] = "incomplete"
            r["errors"].append("TLC exited 0 without reporting a finished check; nothing was verified")
    return r


def summarize(r, cfg, min_distinct):
    status = r["kind"] or ("clean (simulation, not exhaustive)" if r["simulated"] else "clean")
    target = f" ({r['violated']})" if r["violated"] else ""
    print(f"result: {status}{target}   cfg: {cfg.name}   exit: {r['exit']}")
    if r["version"]:
        print(f"tlc: {r['version']}")
    if r["distinct"] is not None:
        print(f"states: {r['generated']} generated, {r['distinct']} distinct, {r['left']} left on queue"
              + (f", depth {r['depth']}" if r["depth"] is not None else ""))
    off = cfg_disabled(cfg)
    if r["coverage"]:
        print("coverage (action: new distinct / times fired):")
        for (name, _), (d, t) in r["coverage"].items():
            mark = "" if t else "   (disabled in cfg)" if name in off else "   <- NEVER FIRED"
            print(f"  {name:<24} {d}:{t}{mark}")
    for e in r["errors"]:
        print("error: " + e)
    if r["trace"]:
        print(f"trace ({len(r['trace'])} states):")
        for s in r["trace"]:
            print(s)
    flags = []
    if r["kind"] is None:
        dead = [n for (n, _), (_, t) in r["coverage"].items() if t == 0 and n not in off]
        if dead:
            flags.append(f"actions never fired: {', '.join(dead)}")
        fired = {n for (n, _), (_, t) in r["coverage"].items() if t}
        if off & fired:
            flags.append(f"{cfg.name} declares disabled, but these fired: {', '.join(sorted(off & fired))}")
        unknown = off - {n for n, _ in r["coverage"]}
        if unknown and r["coverage"]:
            flags.append(f"{cfg.name} declares disabled, but no such action: {', '.join(sorted(unknown))}")
        if r["distinct"] is not None and r["distinct"] < min_distinct:
            flags.append(f"only {r['distinct']} distinct states (< --min-distinct {min_distinct})")
        if r["left"]:
            flags.append(f"{r['left']} states left on queue: search did not finish")
        if not r["coverage"] and r["distinct"] is not None:
            flags.append("no action coverage reported")
    for f in flags:
        print("VACUITY: " + f)
    if r["kind"] == "liveness":
        print("note: TLC does not name the violated temporal property; use a cfg with one PROPERTY to attribute it.")
    return flags


def note(r, verdict):
    RUN.update(verdict=verdict, tlc=r["version"], distinct=r["distinct"], fired=r["violated"])


def check(a):
    r, cfg = run_tlc(a.spec, a.config, a.workers, a.tlc_args)
    flags = summarize(r, cfg, a.min_distinct)
    note(r, r["kind"] or ("vacuity" if flags else "simulated" if r["simulated"] else "clean"))
    if r["kind"] in ("safety", "deadlock", "liveness", "assumption"):
        sys.exit(1)
    if r["kind"]:
        sys.exit(3)
    sys.exit(2 if flags else 0)


def mutant(a):
    src = Path(a.spec).resolve()
    hits = [(f, n) for f in sorted(src.parent.glob("*.tla")) if (n := f.read_text().count(a.old))]
    if not hits:
        RUN["verdict"] = "replace-count"
        die(f"--replace OLD must match exactly once in the modules {src.name} loads; matched nowhere")
    cfg = Path(a.config).resolve()
    if not cfg.is_file():
        die(f"config not found: {cfg}")
    only = only_check(cfg, a.expect)
    with tempfile.TemporaryDirectory(prefix="tla-mutant-") as tmp:
        work = Path(tmp) / "m"
        work.mkdir()
        for f in [*src.parent.glob("*.tla"), *src.parent.glob("*.cfg")]:  # all TLC needs; avoid copying a repo
            shutil.copy2(f, work)
        wcfg = cfg
        if cfg.is_relative_to(src.parent):  # keep a cfg in a subdirectory (models/x.cfg) at its relative path
            wcfg = work / cfg.relative_to(src.parent)
            wcfg.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cfg, wcfg)
        base, _ = run_tlc(work / src.name, wcfg, a.workers, a.tlc_args)
        if base["kind"]:
            note(base, "baseline-not-clean")
            print(f"BASELINE NOT CLEAN: the unmutated spec gives {base['kind']}"
                  + (f" ({base['violated']})" if base["violated"] else "")
                  + f" on {cfg.name}, so a kill would prove nothing. Fix that or pick a clean cfg first.")
            for e in base["errors"]:
                print("error: " + e)
            sys.exit(3)
        # Only modules TLC parsed count: an edit to a sibling the root never loads changes nothing.
        unloaded = [f.name for f, _ in hits if f.name not in base["modules"]]
        hits = [(f, n) for f, n in hits if f.name in base["modules"]]
        if sum(n for _, n in hits) != 1:
            RUN["verdict"] = "replace-count"
            found = ", ".join(f"{f.name} x{n}" for f, n in hits) or "nowhere"
            die(f"--replace OLD must match exactly once in the modules {src.name} loads; matched {found}"
                + (f" (also in {', '.join(unloaded)}, which it does not load)" if unloaded else ""))
        target = hits[0][0]
        (work / target.name).write_text(target.read_text().replace(a.old, a.new))
        ocfg = Path(tmp) / cfg.name  # beside work/, not in it, so it overwrites no copied cfg
        ocfg.write_text(only)
        r, _ = run_tlc(work / src.name, ocfg, a.workers, a.tlc_args)
    exp = a.expect
    print(f"mutant: {target.name}: {a.old!r} -> {a.new!r}   expect: {exp}")
    print(f"baseline: clean on {cfg.name}" + (f", {base['distinct']} distinct states" if base["distinct"] is not None else ""))
    print(f"mutant run: {cfg.name} with {exp} as its only check")
    print(f"TLC: {r['kind'] or 'clean'}" + (f" ({r['violated']})" if r["violated"] else ""))
    if r["kind"] in ("parse", "error", "incomplete"):
        note(r, "invalid")
        print("MUTANT INVALID: mutant does not parse or TLC errored; pick a mutation that stays well-formed")
        for e in r["errors"]:
            print("error: " + e)
        sys.exit(3)
    # The mutant run checks exp alone, so a temporal violation there is exp's.
    props = cfg_section(cfg, "PROPERTY", "PROPERTIES")
    if (r["kind"] == "safety" and r["violated"] == exp) or (r["kind"] == "deadlock" and exp == "deadlock") \
            or (r["kind"] == "liveness" and exp in props):
        verdict = "KILLED"
    elif r["kind"] is None:
        verdict = "SURVIVED"
    else:  # e.g. a mutated ASSUME: TLC stopped before checking exp on every state
        note(r, "inconclusive")
        print(f"INCONCLUSIVE: TLC stopped at {r['violated'] or r['kind']} before checking {exp} on every state")
        sys.exit(2)
    note(r, verdict.lower())
    if r["trace"] and a.trace:
        print("\n".join(r["trace"]))
    print(verdict)
    sys.exit(0 if verdict == "KILLED" else 1)


def tla_value(v, models, where):
    """A JSON value as TLA+. A string that names a model value in the cfg becomes that model value."""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return f"({v})"
    if isinstance(v, str):
        if v in models:
            return v
        if not (v.isascii() and v.isprintable()):
            die(f"{where}: TLA+ strings are printable ASCII, got {v!r}")
        return json.dumps(v)
    if isinstance(v, list):
        return "<<" + ", ".join(tla_value(x, models, where) for x in v) + ">>"
    if isinstance(v, dict) and v:  # a function; with string keys TLC also accepts it as a record
        return "(" + " @@ ".join(f"{tla_value(k, models, where)} :> {tla_value(x, models, where)}"
                                 for k, x in v.items()) + ")"
    die(f"{where}: no TLA+ value for {json.dumps(v)}; log a string, integer, boolean, list, or non-empty object")


def read_trace(path):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as e:  # uncaught, it would exit 1: "does not conform"
        die(f"{path}: {e}")
    rows = []
    for n, line in enumerate(lines, 1):
        try:
            row = json.loads(line)
        except ValueError as e:
            die(f"{path}:{n}: not JSON: {e}")
        if not isinstance(row, dict):
            die(f"{path}:{n}: not a JSON object")
        action, params, state = row.get("action"), row.get("params", []), row.get("state", {})
        if not isinstance(params, list) or not isinstance(state, dict):
            die(f"{path}:{n}: `params` must be a list and `state` an object")
        if n == 1 and (action is not None or not state):
            die(f"{path}:1: the first line is the initial state: a non-empty `state` and no `action`")
        if n > 1 and not (isinstance(action, str) and re.fullmatch(r"[A-Za-z_][\w!]*", action)):
            die(f"{path}:{n}: `action` must name a spec action")
        rows.append((action, params, state))
    if len(rows) < 2:
        die(f"{path}: needs an initial state and at least one step")
    return rows


def trace(a):
    src, cfg, rows = Path(a.spec).resolve(), Path(a.config).resolve(), read_trace(a.log)
    if not src.is_file() or not cfg.is_file():
        die(f"not found: {src if not src.is_file() else cfg}")
    constants = " ".join(cfg_section(cfg, "CONSTANT", "CONSTANTS"))
    bare = re.sub(r'"[^"]*"', '""', constants)  # keep the quotes: an empty value would pair `=` with the next name
    declared = set(re.findall(r"(\w+)\s*(?:=|<-)", bare))
    # Model values are the names assigned with `=`. The spec knows only its own constants, so declare the rest.
    assigned = " ".join(re.findall(r"=\s*(\w+|\{[^=]*\})", bare))
    models = set(re.findall(r"\b[A-Za-z_]\w*", assigned)) - {"TRUE", "FALSE"}
    extra = sorted(models - declared)

    def formula(n, action, params, state):
        where, prime = f"{a.log}:{n}", "'" if action else ""
        # Next rejects an action instance that the spec's own next-state relation does not allow.
        call = action and action + ("(" + ", ".join(tla_value(p, models, where) for p in params) + ")" if params else "")
        parts = [f"tlcTraceLine = {n - 1}", call, a.next, f"tlcTraceLine' = {n}"] if action else [a.init, "tlcTraceLine = 1"]
        return "\n     ".join("/\\ " + p for p in parts
                             + [f"({k}){prime} = {tla_value(v, models, where)}" for k, v in state.items()])

    steps = [formula(n, *row) for n, row in enumerate(rows, 1)]
    module = "---- MODULE TlcTraceCheck ----\nEXTENDS " + src.stem + ", Integers, TLC\n" \
        + (f"CONSTANTS {', '.join(extra)}\n" if extra else "") + "VARIABLE tlcTraceLine\nTlcTraceInit ==\n     " \
        + steps[0] + "\nTlcTraceNext ==\n  \\/ " + "\n  \\/ ".join(steps[1:]) + "\n"

    def run(stop):  # TLC "violates" TlcTraceUnfinished exactly when some behavior matches lines 1..stop
        with tempfile.TemporaryDirectory(prefix="tla-trace-") as tmp:
            for f in src.parent.glob("*.tla"):
                shutil.copy2(f, tmp)
            (Path(tmp) / "TlcTraceCheck.tla").write_text(module + f"TlcTraceUnfinished == tlcTraceLine # {stop}\n====\n")
            (Path(tmp) / "TlcTraceCheck.cfg").write_text(
                "INIT TlcTraceInit\nNEXT TlcTraceNext\nINVARIANT TlcTraceUnfinished\nCHECK_DEADLOCK FALSE\n"
                + "CONSTANTS\n" + constants + "\n" + "".join(f"{m} = {m}\n" for m in extra))
            return run_tlc(Path(tmp) / "TlcTraceCheck.tla", None, "1", [])[0]

    r = run(len(rows))
    conforms = r["kind"] == "safety" and r["violated"] == "TlcTraceUnfinished"
    note(r, "conforms" if conforms else r["kind"] or "nonconforming")
    RUN["fired"] = None  # TlcTraceUnfinished is this script's own probe
    if conforms:
        unchecked = sum(not state for _, _, state in rows)
        print(f"CONFORMS: {a.log}: {len(rows)} lines match {src.name}"
              + (f"; {unchecked} constrain no state" if unchecked else ""))
        if not any(state for _, _, state in rows[1:]):
            RUN["verdict"] = "vacuity"
            print("VACUITY: no step constrains state, so only the action order was checked")
            sys.exit(2)
        sys.exit(0)
    if r["kind"]:
        print(f"TLC: {r['kind']}")
        for e in r["errors"]:
            print("error: " + e)
        sys.exit(3)
    last = r["depth"] or 0
    print(f"DOES NOT CONFORM: {a.log}:{last + 1} (lines 1-{last} match)" if last else f"DOES NOT CONFORM: {a.log}:1")
    print("line: " + Path(a.log).read_text().splitlines()[last])
    if last:
        print("one behavior that matches up to there:")
        print("\n".join(run(last)["trace"]))
    sys.exit(1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="download tla2tools.jar into $XDG_CACHE_HOME/tla-model")
    sub.add_parser("translate", help="translate a PlusCal algorithm to TLA+ in place").add_argument("spec")
    for name in ("check", "mutant"):
        s = sub.add_parser(name)
        s.add_argument("spec")
        s.add_argument("-c", "--config", required=(name == "mutant"))
        s.add_argument("--workers", default="auto")
        s.add_argument("--tlc-args", nargs=argparse.REMAINDER, default=[],
                       help="remaining args go to TLC verbatim, e.g. --tlc-args -simulate num=1000 -depth 50")
    sub.choices["check"].add_argument("--min-distinct", type=int, default=2,
                                      help="flag vacuity below this many distinct states (default 2)")
    m = sub.choices["mutant"]
    m.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"), required=True)
    m.add_argument("--expect", required=True, help="invariant/action-property name, temporal property name, or 'deadlock'")
    m.add_argument("--trace", action="store_true", help="print the killing trace")
    t = sub.add_parser("trace")
    t.add_argument("spec")
    t.add_argument("-c", "--config", required=True)
    t.add_argument("log", help="JSON Lines, one object per step")
    t.add_argument("--init", default="Init", help="the spec's initial predicate (default Init)")
    t.add_argument("--next", default="Next", help="the spec's next-state relation (default Next)")
    st = sub.add_parser("step", help="record what a loop step did: changed, none, or skipped")
    st.add_argument("n", type=int, choices=range(1, 9), metavar="N", help="loop step, 1-8")
    st.add_argument("effect", choices=("changed", "none", "skipped"))
    a = p.parse_args()
    if getattr(a, "spec", None):
        RUN["example"] = Path(a.spec).resolve().parent == Path(__file__).resolve().parent.parent / "examples"
    if a.cmd == "mutant":
        a.old, a.new = a.replace
    run = {"fetch": fetch, "translate": lambda: translate(a.spec), "mutant": lambda: mutant(a),
           "trace": lambda: trace(a), "check": lambda: check(a),
           "step": lambda: RUN.update(step=a.n, verdict=a.effect)}[a.cmd]
    start, code = time.monotonic(), 1  # an uncaught exception exits 1
    try:
        run()
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        raise
    finally:
        record(a.cmd, code, time.monotonic() - start)


def record(cmd, code, secs):
    """Append this run to the local log. Logging never changes the output or the exit code."""
    sid = os.environ.get("TLA_MODEL_SESSION") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cmd": cmd, "exit": code,
           "session": hashlib.sha256(sid.encode()).hexdigest()[:8] if sid else None,
           "verdict": None, "tlc": None, "distinct": None, "fired": None, **RUN, "secs": round(secs, 1)}
    path = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "tla-model" / "runs.jsonl"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:  # one short line, one append write
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    main()
