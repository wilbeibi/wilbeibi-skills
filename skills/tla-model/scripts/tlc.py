#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Run TLC and report results, coverage, and vacuity signals; check mutants and implementation traces.

  tlc.py fetch [--replace]                  download tla2tools.jar into the cache; a download that
      differs from the cached jar is refused without --replace. TLA2TOOLS_SHA256 pins the jar
      results were produced with: any other jar is refused. check prints the jar's sha256.
  tlc.py lint [DIR|FILE ...]                fairness terms with no mechanism comment, strong fairness,
      a directory with no liveness cfg, SYMMETRY in a liveness cfg; exit 1 on a finding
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

Long runs. One TLC search runs at a time per machine: a second call waits in a queue (a lock file in
the cache directory) and says so on stderr, because two exhaustive searches share the cores and each
takes the JVM's default heap, a quarter of the machine's memory, so both finish later than one after
the other. TLA_MODEL_NO_QUEUE=1 runs beside the holder. Once a search has run --progress seconds
(default 60) it prints a `progress:` line on stderr for each of TLC's progress reports, about one a
minute, with the trend of the state queue; a queue that keeps growing will not finish at these bounds. --budget SECS
(default $TLA_MODEL_BUDGET, else 900; 0 = no limit) stops a search that has not finished and reports
`result: budget`, exit 3. A finished exhaustive result is kept in the cache directory under the cfg
text, the code of every module the search loaded, the TLC jar, the workers, and the TLC args; an
identical call prints it again with a `cached:` line instead of searching. A mutant reuses its baseline,
and a repeated mutant its own search; the baseline runs with the default workers whatever --workers says,
so it is the result a plain `check` of the cfg kept. Comments are not code: a module that differs only in comments
gets the kept result, with a second `cached:` line saying so, because the line numbers in a kept trace
are those of the text that was searched (a module with PlusCal in it is compared whole). This matters
most for liveness: TLC returns a different counterexample from one search to the next on the same
input, so the kept result is the only stable one. --fresh (or TLA_MODEL_FRESH=1) searches again. A kept
result is the search's printed fields, so the cache directory holds traces (spec text) and the paths
of the modules TLC parsed; the run log below does not.

Each run appends one metadata line to $XDG_STATE_HOME/tla-model/runs.jsonl (default
~/.local/state/tla-model): time, subcommand, verdict, exit, TLC version, distinct states, the property
that fired, seconds; the cfg's shape (check counts and feature switches, no names); whether the spec is
the bundled example; the workers, the seconds spent queued, whether the result came from the cache, and
an 8-hex hash of the first search's inputs (for `check`, the same hash twice, neither cached, is one
search run twice; a mutant row carries its baseline's hash); an
8-hex hash of $TLA_MODEL_SESSION or $CLAUDE_CODE_SESSION_ID that groups one session's runs, and one of
the spec's directory that groups an effort across sessions and agents. A search stopped by its budget or
by a signal is recorded as `budget` or `interrupted` with the distinct states it had reached. That
property name is the only spec text; no paths, messages, or --replace strings. The file grows until
deleted.

A cfg that switches features off names their actions on a `\\* disabled: Crash, Requeue` line;
check then accepts them as unfired and flags any of them that fires or does not exist.

Exit: 0 clean (check), killed (mutant), or conforms (trace); 1 violation, survived, or does not conform;
2 vacuity or inconclusive result; 3 setup, parse, or TLC error, a failing baseline, or a search that its
budget or a signal stopped.
"""
import argparse
import contextlib
import functools
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import NoReturn

try:
    import fcntl
except ImportError:  # Windows: no queue; searches run side by side
    fcntl = None

# The v1.8.0 pre-release, which upstream rebuilds in place. releases/latest skips pre-releases and
# serves v1.7.4 (2024-08), which rejects ALIAS in a cfg. The jar moves, so check prints its version.
JAR_URL = "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "tla-model"
MSG = re.compile(r"@!@!@STARTMSG (\d+):(\d) @!@!@\n(.*?)@!@!@ENDMSG \1 @!@!@", re.S)
COVER = re.compile(r"^<(\w+) line (\d+).*?>: (\d+):(\d+)$")
STATS = re.compile(r"([\d,]+) states generated, ([\d,]+) distinct states found, ([\d,]+) states left")
DEPTH = re.compile(r"depth of the complete state graph search is (\d+)")
# "Progress(31) at 2026-12-02 08:40:01: 75,576,568 states generated (...), 11,427,272 distinct states
# found (...), 1,203 states left on queue." TLC prints one about every minute.
PROGRESS = re.compile(r"Progress\((\d+)\) at .*?: ([\d,]+) states generated.*?([\d,]+) distinct states found"
                      r".*?([\d,]+) states left on queue")
CFG_KEYWORDS = r"\b(?:SPECIFICATION|INIT|NEXT|CONSTANTS?|INVARIANTS?|PROPERTY|PROPERTIES|CONSTRAINTS?|" \
               r"ACTION_CONSTRAINTS?|SYMMETRY|VIEW|CHECK_DEADLOCK|POSTCONDITION|ALIAS)\b"
# The run record main() appends; subcommands fill it from closed values only, never spec text or paths.
RUN = {}
# Set once in main(). budget and progress are seconds, 0 = off; fresh searches even when a result is kept.
OPT = {"budget": 0, "progress": 60, "fresh": False}
LIVE = {"proc": None, "distinct": None}  # the running TLC and its last progress, for the signal handler
# Tested with TLC 2.19 (-tool message codes). Exit codes 11/12/13/150 observed; 10 from TLC docs.
# Messages are parsed first; exit codes are the fallback.
EXIT_KIND = {10: "assumption", 11: "deadlock", 12: "safety", 13: "liveness", 150: "parse"}


def die(msg) -> NoReturn:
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


def jar_pin():
    """TLA2TOOLS_SHA256: the jar a set of results was produced with (at least 16 hex digits), or ''."""
    pin = os.environ.get("TLA2TOOLS_SHA256", "").strip().lower()
    if pin and not re.fullmatch(r"[0-9a-f]{16,64}", pin):
        die(f"TLA2TOOLS_SHA256={pin}: give at least 16 hex digits of the jar's sha256")
    return pin


@functools.cache
def jar_path():
    env = os.environ.get("TLA2TOOLS_JAR")
    if env:
        if not Path(env).is_file():
            die(f"TLA2TOOLS_JAR={env} does not exist")
        path = env
    elif (CACHE / "tla2tools.jar").is_file():
        path = str(CACHE / "tla2tools.jar")
    else:
        die(f"tla2tools.jar not found: run `{sys.argv[0]} fetch` or set TLA2TOOLS_JAR")
    pin = jar_pin()
    if pin and not file_sha(path).startswith(pin):
        die(f"{path} has sha256 {file_sha(path)[:16]}, not TLA2TOOLS_SHA256={pin[:16]}: results from different "
            "jars are not comparable; copy the pinned jar here or unset the pin")
    return path


@functools.cache
def jar_sha():
    return file_sha(jar_path())


def fetch(replace):
    """Download the jar. Upstream rebuilds v1.8.0 in place, so a download that differs from the cached jar
    is refused unless --replace: results searched with different jars are not comparable."""
    CACHE.mkdir(parents=True, exist_ok=True)
    dest, tmp = CACHE / "tla2tools.jar", CACHE / "tla2tools.jar.part"
    with urllib.request.urlopen(JAR_URL, timeout=60) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    new, pin = file_sha(tmp), jar_pin()
    if pin and not new.startswith(pin):
        tmp.unlink()
        die(f"the download has sha256 {new[:16]}, not TLA2TOOLS_SHA256={pin[:16]}: upstream rebuilt the jar; "
            "copy the pinned jar from a machine that has it")
    if dest.is_file() and file_sha(dest) != new and not replace:
        tmp.unlink()
        die(f"the download (sha256 {new[:16]}) differs from the cached jar ({file_sha(dest)[:16]}): upstream "
            "rebuilt it in place. The cached jar is kept so results stay comparable; --replace switches")
    tmp.replace(dest)
    print(dest)
    print(f"jar: sha256 {new[:16]}")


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


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def code_text(text: str) -> str:
    """A module's text without its comments: `\\*` to the end of the line and `(* *)`, which nests; neither
    starts inside a string. Each comment character becomes a space (a tab stays a tab), so every token
    keeps its column, which bulleted /\\ and \\/ lists depend on; trailing blanks and lines left empty go.
    A module with PlusCal in it is returned whole: its algorithm is a comment that `translate` reads."""
    if "--algorithm" in text or "--fair" in text:
        return text
    out: list[str] = []
    i, n, depth = 0, len(text), 0

    def blank(chunk: str) -> str:
        return "".join(c if c in "\n\t" else " " for c in chunk)

    while i < n:
        two = text[i:i + 2]
        if depth:
            depth += (two == "(*") - (two == "*)")
            step = 2 if two in ("(*", "*)") else 1
            out.append(blank(text[i:i + step]))
            i += step
        elif two == "(*":
            depth = 1
            out.append("  ")
            i += 2
        elif two == "\\*":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(blank(text[i:j]))
            i = j
        elif text[i] == '"':  # a string ends at its quote, or at the line end if it is malformed
            j = i + 1
            while j < n and text[j] not in '"\n':
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            out.append(text[i:j])
            i = j
        else:
            out.append(text[i])
            i += 1
    return "\n".join(line for line in (ln.rstrip() for ln in "".join(out).split("\n")) if line)


def code_sha(path: Path | str) -> str:
    """What a kept result is compared on: the module's code, so a comment edit does not search again."""
    return hashlib.sha256(code_text(Path(path).read_text()).encode()).hexdigest()


def result_file(spec, cfg, workers, extra, salt=""):
    """Where the result for this spec name, cfg text, jar, workers, and TLC args is kept. The modules are
    not in the name: a search records the modules it loaded, and a lookup compares their code. salt
    gives each mutant its own place; without it every mutant of one cfg and property would share one."""
    jar = Path(jar_path()).stat()
    ident = json.dumps([spec.name, cfg.read_text(), workers, list(extra), jar.st_size, jar.st_mtime_ns]
                       + ([salt] if salt else []))
    return CACHE / "results" / (hashlib.sha256(ident.encode()).hexdigest()[:32] + ".json")


def cached_result(spec, at):
    """The kept result, if every module that search loaded from the spec's directory still has the same
    code there. A result kept before comments were left out of the comparison holds whole-file hashes:
    it answers an unchanged file and is then rewritten in the current form."""
    try:
        kept = json.loads(at.read_text())
        now = {name: (code_sha(spec.parent / name), file_sha(spec.parent / name)) for name in kept["own"]}
        whole = kept.get("whole")
        if whole is None:
            if any(sha != now[name][1] for name, sha in kept["own"].items()):
                return None
            kept["own"], kept["whole"] = ({name: v[i] for name, v in now.items()} for i in (0, 1))
            write_kept(at, kept)
        elif any(sha != now[name][0] for name, sha in kept["own"].items()):
            return None
        r = kept["result"]
        r["coverage"] = {(n, line): (d, t) for n, line, d, t in r["coverage"]}
        r["modules"], r["own"] = set(r["modules"]), sorted(kept["own"])
        r["cached"] = f"{kept['ts']} in {kept['secs']}s"
        r["comments_differ"] = any(sha != now[name][1] for name, sha in kept["whole"].items())
        return r
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write_kept(at: Path, kept: dict) -> None:
    try:
        at.parent.mkdir(parents=True, exist_ok=True)
        tmp = at.with_suffix(f".{os.getpid()}.part")
        tmp.write_text(json.dumps(kept))
        tmp.replace(at)
    except OSError:
        pass


@functools.cache
def jar_modules():
    """Names of the modules that ship in the TLC jar; a search reads those from the jar, whatever is on disk."""
    with zipfile.ZipFile(jar_path()) as z:
        return {Path(n).name for n in z.namelist() if n.endswith(".tla")}


def own_modules(spec, r):
    """The modules a search loaded from the spec's directory, and whether it loaded any from elsewhere
    other than the jar (a library path): those cannot be compared later."""
    home = spec.parent.resolve()
    own = sorted(Path(p).name for p in r["parsed"] if Path(p).parent.resolve() == home)
    elsewhere = [p for p in r["parsed"] if Path(p).parent.resolve() != home and Path(p).name not in jar_modules()]
    return own, bool(elsewhere)


def keep_result(spec, at, r, secs):
    """Keep a finished exhaustive search whose every input can be compared on the next call."""
    if r["kind"] not in (None, "safety", "deadlock", "liveness", "assumption") or r["simulated"]:
        return
    if not r["own"] or r["elsewhere"]:
        return
    write_kept(at, {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "secs": round(secs, 1),
                    "own": {name: code_sha(spec.parent / name) for name in r["own"]},
                    "whole": {name: file_sha(spec.parent / name) for name in r["own"]},
                    "result": {**r, "modules": sorted(r["modules"]),
                               "coverage": [[n, line, d, t] for (n, line), (d, t) in r["coverage"].items()]}})


@contextlib.contextmanager
def machine_slot():
    """Hold the machine's one search slot. flock frees it when this process ends, however it ends."""
    if fcntl is None or os.environ.get("TLA_MODEL_NO_QUEUE"):
        yield
        return
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(CACHE / "tlc.lock", "a+") as f:
        start, told = time.monotonic(), 0.0
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                waited = time.monotonic() - start
                if waited >= told:
                    f.seek(0)
                    print(f"queued {int(waited)}s: another TLC search holds this machine "
                          f"({f.read().strip() or 'holder unknown'}); TLA_MODEL_NO_QUEUE=1 runs beside it",
                          file=sys.stderr, flush=True)
                    told = waited + 60
                time.sleep(0.5)
        RUN["waited"] = round(RUN.get("waited", 0) + time.monotonic() - start, 1)
        f.seek(0)
        f.truncate()
        f.write(f"pid {os.getpid()} since {time.strftime('%H:%M:%S')}")
        f.flush()
        yield


def pump(proc):
    """Collect TLC's output while it runs, print progress, and stop it at the budget.
    Returns the output, whether the budget stopped it, and TLC's last progress report or None."""
    lines, seen, seen_at = [], [], []  # seen: (depth, generated, distinct, left) per progress report, and when

    def read():
        for line in proc.stdout:
            lines.append(line)
            m = PROGRESS.search(line) if "states left on queue" in line else None
            if m:
                seen_at.append(time.monotonic())
                seen.append(tuple(int(x.replace(",", "")) for x in m.groups()))
                LIVE["distinct"] = seen[-1][2]

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    start, due, shown, printed, stopped = time.monotonic(), OPT["progress"], None, 0, False
    while True:
        try:
            proc.wait(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            pass
        ran = time.monotonic() - start
        if OPT["budget"] and ran > OPT["budget"]:
            stopped = True
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            break
        # A line for each new report from TLC, and one when none came for a while: the search is alive.
        if OPT["progress"] and ran >= OPT["progress"] and (len(seen) > printed or ran >= due):
            due = ran + 1.5 * OPT["progress"]
            took = f"{int(ran) // 60}m{int(ran) % 60:02d}s"
            if seen:
                fresh, printed, (depth, _, distinct, left) = len(seen) > printed, len(seen), seen[-1]
                trend = "" if shown is None or not fresh else \
                    " (growing)" if left > shown else " (shrinking)" if left < shown else " (flat)"
                shown, age = left, int(time.monotonic() - seen_at[-1])
                print(f"progress: {took}  {distinct:,} distinct, {left:,} on queue{trend}, depth {depth}"
                      + (f" (TLC's count from {age}s ago)" if age >= 5 else ""), file=sys.stderr, flush=True)
            else:
                print(f"progress: {took}  no state count from TLC yet", file=sys.stderr, flush=True)
    reader.join(timeout=5)
    return "".join(lines), stopped, seen[-1] if seen else None


def run_tlc(spec, cfg, workers, extra, salt=""):
    spec = Path(spec).resolve()
    cfg = Path(cfg).resolve() if cfg else spec.with_suffix(".cfg")
    if not cfg.is_file():
        die(f"config not found: {cfg}")
    RUN.setdefault("cfg", cfg_shape(cfg))  # the first run's cfg: a mutant's baseline, not its one-check copy
    RUN.setdefault("workers", workers)
    kept_at = result_file(spec, cfg, workers, extra, salt)
    r = None if OPT["fresh"] else cached_result(spec, kept_at)
    if r:
        RUN.setdefault("cached", True)
    else:
        RUN["cached"] = False  # one real search makes the whole call a search
        with machine_slot(), tempfile.TemporaryDirectory(prefix="tlc-meta-") as meta:
            cmd = [java_bin(), "-XX:+UseParallelGC", "-cp", jar_path(), "tlc2.TLC", "-tool",
                   "-coverage", "1", "-workers", workers, "-metadir", meta,
                   "-config", str(cfg), *extra, spec.name]
            start = time.monotonic()
            proc = subprocess.Popen(cmd, cwd=spec.parent, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            LIVE.update(proc=proc, distinct=None)
            try:
                out, stopped, last = pump(proc)
            finally:
                LIVE["proc"] = None
            secs = time.monotonic() - start
        r = parse(out, proc.returncode)
        r["own"], r["elsewhere"] = own_modules(spec, r)
        if stopped:
            r["kind"], r["violated"], r["trace"] = "budget", None, []
            if last:
                r["depth"], r["generated"], r["distinct"], r["left"] = last
            reached = f"{r['distinct']:,} distinct states, {r['left']:,} on queue" if last else "no state count yet"
            r["errors"] = [f"the search did not finish within the {OPT['budget']}s budget ({reached}); nothing was "
                           "verified. Shrink a bound or add SYMMETRY, or rerun in the background with a larger "
                           "--budget (0 = no limit)"]
        keep_result(spec, kept_at, r, secs)
    shas = "".join(code_sha(spec.parent / m) for m in r["own"])
    RUN.setdefault("key", hashlib.sha256((kept_at.stem + shas).encode()).hexdigest()[:8])
    return r, cfg


def parse(out, code):
    msgs = [(int(c), int(sev), body.strip()) for c, sev, body in MSG.findall(out)]
    parsed = re.findall(r"^Parsing file (.+\.tla)$", out, re.M)
    r = {"exit": code, "kind": None, "violated": None, "errors": [], "trace": [], "simulated": False, "version": None,
         "coverage": {}, "generated": None, "distinct": None, "left": None, "depth": None,
         "modules": {Path(p).name for p in parsed}, "parsed": parsed}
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
    if r.get("cached"):
        print(f"cached: identical spec, cfg, and TLC searched at {r['cached']}; --fresh searches again")
        if r.get("comments_differ"):
            print("cached: comments changed since that search; line numbers below are those of the text it read")
    if r["version"]:
        print(f"tlc: {r['version']}")
    print(f"jar: sha256 {jar_sha()[:16]}")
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
    RUN.update(verdict=verdict, tlc=r["version"], jar=jar_sha()[:16], distinct=r["distinct"], fired=r["violated"])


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
        # The baseline needs a verdict, not a stable trace: default workers, so it is the kept result of
        # a plain `check` of this cfg and not a second, one-worker search of the same states.
        RUN["workers"] = a.workers
        base, _ = run_tlc(work / src.name, wcfg, "auto", a.tlc_args)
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
        r, _ = run_tlc(work / src.name, ocfg, a.workers, a.tlc_args,
                       salt=hashlib.sha256(json.dumps([target.name, a.old, a.new]).encode()).hexdigest())
    exp = a.expect
    print(f"mutant: {target.name}: {a.old!r} -> {a.new!r}   expect: {exp}")
    print(f"baseline: clean on {cfg.name}" + (f", {base['distinct']} distinct states" if base["distinct"] is not None else "")
          + (f" (cached: searched at {base['cached']})" if base.get("cached") else ""))
    print(f"mutant run: {cfg.name} with {exp} as its only check"
          + (f" (cached: searched at {r['cached']})" if r.get("cached") else ""))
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
    last = (r["depth"] or 0) if r["distinct"] else 0  # TLC 2.19 reports depth 1 when no initial state matches
    print(f"DOES NOT CONFORM: {a.log}:{last + 1} (lines 1-{last} match)" if last else f"DOES NOT CONFORM: {a.log}:1")
    print("line: " + Path(a.log).read_text().splitlines()[last])
    if last:
        print("one behavior that matches up to there:")
        print("\n".join(run(last)["trace"]))
    sys.exit(1)


FAIR = re.compile(r"\b([WS])F_")


def lint(paths):
    """Loop rules a search does not check (step 4): a fairness term with no comment naming its mechanism,
    strong fairness, a directory whose cfgs check no temporal property, and SYMMETRY in a liveness cfg.
    A comment above a run of fairness lines covers the run. Exit 1 on any finding."""
    tlas, cfgs = [], []
    for root in [Path(p) for p in (paths or ["."])]:
        found = [root] if root.is_file() else sorted(root.rglob("*"))
        for f in found:
            # Skip hidden directories below the root only: the root itself may sit under one (~/.claude).
            inside = f.relative_to(root).parts if f != root else ()
            if f.is_file() and not any(part.startswith(".") for part in inside):
                {".tla": tlas, ".cfg": cfgs}.get(f.suffix, []).append(f)
    findings, notes = [], []
    for t in tlas:
        raw = t.read_text().splitlines()
        # Blank out block comments, keeping the lines, so a fairness term quoted in one is not code.
        body = re.sub(r"\(\*.*?\*\)", lambda m: re.sub(r"[^\n]", " ", m.group(0)), "\n".join(raw), flags=re.S)
        code = [line.split("\\*", 1)[0] for line in body.split("\n")]
        for i, line in enumerate(code):
            m = FAIR.search(line)
            if not m:
                continue
            j = i - 1
            while j >= 0 and (not raw[j].strip() or (FAIR.search(code[j]) and "\\*" not in raw[j])):
                j -= 1
            above = raw[j].strip() if j >= 0 else ""
            if not ("\\*" in raw[i] or above.startswith("\\*") or above.endswith("*)")):
                findings.append(f"{t}:{i + 1}: fairness term names no mechanism: {raw[i].strip()[:90]}")
            elif re.search(r"\bSF_", line):
                notes.append(f"{t}:{i + 1}: strong fairness: if weak fairness failed because the action is only "
                             "sometimes enabled, first check that the model is not looser than the code")
    # A top-level spec with no fairness, which no module beside it adds fairness to, can check no liveness.
    codes = {t: re.sub(r"\\\*.*", "", re.sub(r"\(\*.*?\*\)", "", t.read_text(), flags=re.S)) for t in tlas}
    for t, text in codes.items():
        if FAIR.search(text) or not re.search(r"^\s*Next\s*==", text, re.M):
            continue
        if not any(o.parent == t.parent and re.search(rf"\b{re.escape(t.stem)}\b", c) and FAIR.search(c)
                   for o, c in codes.items() if o != t):
            notes.append(f"{t}: no fairness here or in a module beside it that uses it: liveness is unchecked "
                         "for every requirement of this spec; say why in the report")
    by_dir = {}
    for c in cfgs:
        by_dir.setdefault(c.parent.parent if c.parent.name == "models" else c.parent, []).append(c)
    for d, group in sorted(by_dir.items()):
        live = [c for c in group if cfg_section(c, "PROPERTY", "PROPERTIES")]
        if not live:
            findings.append(f"{d}: no cfg checks a temporal property; give each 'must eventually' requirement a "
                            "liveness cfg, or say in the report why there is none")
        findings += [f"{c}: SYMMETRY in a liveness cfg" for c in live if cfg_section(c, "SYMMETRY")]
    for line in findings + ["note: " + n for n in notes]:
        print(line)
    print(f"lint: {len(findings)} finding(s), {len(tlas)} spec(s), {len(cfgs)} cfg(s)")
    RUN.update(verdict="findings" if findings else "clean")
    if findings:
        sys.exit(1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="download tla2tools.jar into $XDG_CACHE_HOME/tla-model").add_argument(
        "--replace", action="store_true", help="replace a cached jar the download differs from")
    sub.add_parser("lint", help="check fairness comments and liveness coverage without searching").add_argument(
        "paths", nargs="*", help="spec directories or files (default .)")
    sub.add_parser("translate", help="translate a PlusCal algorithm to TLA+ in place").add_argument("spec")
    for name in ("check", "mutant"):
        s = sub.add_parser(name)
        s.add_argument("spec")
        s.add_argument("-c", "--config", required=(name == "mutant"))
        s.add_argument("--workers", default="auto")
        s.add_argument("--budget", type=int, metavar="SECS",
                       help="stop a search that has not finished (default $TLA_MODEL_BUDGET, else 900; 0 = no limit)")
        s.add_argument("--progress", type=int, default=60, metavar="SECS",
                       help="print a progress line on stderr this often (default 60; 0 = never)")
        s.add_argument("--fresh", action="store_true", help="search even when an identical run's result is kept")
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
    budget = getattr(a, "budget", None)
    if budget is None:
        env = os.environ.get("TLA_MODEL_BUDGET", "900")
        if not env.isdigit():
            p.error(f"TLA_MODEL_BUDGET={env}: not a number of seconds")
        budget = int(env)
    OPT.update(budget=budget, progress=getattr(a, "progress", 60),
               fresh=getattr(a, "fresh", False) or bool(os.environ.get("TLA_MODEL_FRESH")))
    for sig in (signal.SIGTERM, signal.SIGINT, getattr(signal, "SIGHUP", signal.SIGTERM)):
        signal.signal(sig, interrupted)
    if getattr(a, "spec", None):
        where = Path(a.spec).resolve().parent
        RUN["example"] = where == Path(__file__).resolve().parent.parent / "examples"
        RUN["effort"] = hashlib.sha256(str(where).encode()).hexdigest()[:8]
    if a.cmd == "mutant":
        a.old, a.new = a.replace
    run = {"fetch": lambda: fetch(a.replace), "lint": lambda: lint(a.paths),
           "translate": lambda: translate(a.spec), "mutant": lambda: mutant(a),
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


def interrupted(signum, _frame):
    """A signal (a caller's timeout, Ctrl-C) ends the search; the run is still recorded."""
    proc = LIVE["proc"]
    if proc and proc.poll() is None:
        proc.terminate()
    RUN.update(verdict="interrupted", distinct=LIVE["distinct"])
    print(f"interrupted by signal {signum}: the search did not finish; nothing was verified", file=sys.stderr)
    sys.exit(3)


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
