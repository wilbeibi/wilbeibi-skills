#!/usr/bin/env python3
"""Sloppiness probe for a change: clone, complexity, and slop-rule findings
restricted to touched lines, plus base-vs-head metrics for the changed files.

    slop.py [BASE] [--scope DIR] [--all] [--budget N]

Compares the working tree against where HEAD left BASE (default: HEAD), so a
BASE that moved on costs nothing. Without --scope, neighbor-clone scans cover
the touched directories (pass --scope . for the whole repo). Output is file:line
leads for the reviewer; a lead is not a finding until it names the tangle.
With --budget N, exits 3 if production net lines (tests/docs/locks excluded)
exceed N.

Backends: scb-check (SlopCodeBench's tool) for the languages it parses, lizard
for the rest (Go, Java, C#, ...). Lizard's clone detector is weaker and its
verbosity counts only clones, so its numbers are comparable to a repo's own
history, not to scb-check's.
"""
import concurrent.futures
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

SCB = ["uvx", "scb-check", "check"]
SCB_EXT = {".py", ".rs", ".js", ".jsx", ".ts", ".tsx", ".zig", ".hs",
           ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".h"}
LIZARD_LANG = {".go": "go", ".java": "java", ".c": "cpp", ".cs": "csharp",
               ".swift": "swift", ".kt": "kotlin", ".rb": "ruby", ".php": "php",
               ".scala": "scala", ".lua": "lua", ".m": "objectivec"}
# Used only when the repo has no scb-check config of its own; minified vendor
# bundles and build/dependency trees make clone detection run for minutes.
DEFAULT_EXCLUDE = [
    "**/vendor/**", "**/third_party/**", "**/node_modules/**", "**/target/**",
    "**/.next/**", "**/__pycache__/**", "**/.venv/**", "**/*.min.js", "**/*.min.css",
]
HEADER = re.compile(r"^([A-Za-z_-]+)(?:\[([\w-]+)\])?: (.+)$")
LOC = re.compile(r"^\s*┌─ (.+?):(\d+)(?::\d+)?\s*$")
METRIC = re.compile(r"^\s*= (.+)$")
LIZ_FUNC = re.compile(r"^\s*(\d+)\s+(\d+)\s+\d+\s+\d+\s+\d+\s+(\S+?)@(\d+)-(\d+)@(.+)$")
LIZ_DUP = re.compile(r"^(.+?):(\d+) ~ (\d+)$")
CC_THRESHOLD = 10
TEST_DIRS = {"test", "tests", "__tests__", "testdata", "fixtures", "spec", "specs"}
DOC_OR_LOCK_EXT = {".md", ".rst", ".txt", ".lock"}
LOCK_NAMES = {
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
    "go.sum", "cargo.lock", "flake.lock", "uv.lock",
}
CONFIG = []  # temp scb-check config path, set once in main


def file_bucket(path):
    if is_test(path):
        return "tests"
    base = os.path.basename(path).lower()
    if base in LOCK_NAMES or os.path.splitext(base)[1] in DOC_OR_LOCK_EXT:
        return "docs"
    return "prod"


def is_test(path):
    parts = [p.lower() for p in os.path.normpath(path).split(os.sep)]
    if any(p in TEST_DIRS for p in parts[:-1]):
        return True
    stem = os.path.splitext(parts[-1])[0]
    raw_stem = os.path.splitext(os.path.basename(path))[0]
    return (stem.startswith("test_")
            or stem.endswith(("_test", "_tests", "_spec", ".test", ".spec"))
            or raw_stem.endswith(("Test", "Tests", "Spec")))


def die(msg):
    print(f"slop.py: {msg}", file=sys.stderr)
    sys.exit(1)


def git(*args):
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args],
                       capture_output=True, text=True, errors="replace")
    if r.returncode:
        die(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def strip_prefix(text, tmp):
    for prefix in (os.path.realpath(tmp), tmp):
        text = text.replace(prefix + os.sep, "")
    return text


# --- scb-check backend -------------------------------------------------------

def default_config(root):
    """Path to a temp scb-check.toml, or None if the repo configures scb-check."""
    if os.path.exists(os.path.join(root, "scb-check.toml")):
        return None
    try:
        with open(os.path.join(root, "pyproject.toml")) as f:
            if "[tool.scb-check]" in f.read():
                return None
    except OSError:
        pass
    path = os.path.join(tempfile.mkdtemp(prefix="slop-cfg-"), "scb-check.toml")
    with open(path, "w") as f:
        f.write("exclude = " + json.dumps(DEFAULT_EXCLUDE) + "\n")
    return path


def scb(path, as_json=False):
    cmd = SCB + [path] + (["--output-format", "json"] if as_json else [])
    if CONFIG and CONFIG[0]:
        cmd += ["--config", CONFIG[0]]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode and not r.stdout.strip():
        tail = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"exit {r.returncode}"
        # Last line only: rich tracebacks quote this message as source context.
        if "no supported source files" in tail:
            return {} if as_json else ""
        raise RuntimeError(f"scb-check on {path}: {tail}")
    return json.loads(r.stdout) if as_json else r.stdout


def parse_scb(text):
    """Yield (kind, rule, msg, [(path, line, end)...], metric_str); end is None
    when the tool reports only a start line."""
    cur, locs = None, []
    for line in text.splitlines():
        m = HEADER.match(line)
        if m and not line.startswith(" "):
            if cur:
                yield cur
            locs = []
            cur = [m.group(1), m.group(2), m.group(3), locs, ""]
            continue
        if not cur:
            continue
        m = LOC.match(line)
        if m:
            locs.append((os.path.normpath(m.group(1)), int(m.group(2)), None))
            continue
        m = METRIC.match(line)
        if m:
            cur[4] = m.group(1).split(" (threshold")[0]
    if cur:
        yield cur


def scb_metrics(files, base):
    with Materialized(files, base) as tmp:
        try:
            return scb(tmp, as_json=True)
        except RuntimeError as e:
            die(str(e))


def scb_findings(files, scope):
    scopes = [scope] if isinstance(scope, str) else list(scope)
    try:
        out = []
        for s in scopes:
            out.extend(parse_scb(scb(s)))
        return out
    except RuntimeError as e:
        # scb-check aborts the whole scan on one unparsable file; degrade to the
        # changed files so the reviewer still gets leads, minus cross-repo clones.
        print(f"full scb-check scan failed ({e}); its findings cover changed files"
              " only, clones against unchanged code are not detected")
    with Materialized(files, None) as tmp:
        try:
            return list(parse_scb(strip_prefix(scb(tmp), tmp)))
        except RuntimeError as e:
            die(str(e))


# --- lizard backend ----------------------------------------------------------

def lizard(paths, files):
    """Parsed lizard run over `paths`, languages taken from `files`' extensions."""
    targets = [paths] if isinstance(paths, str) else list(paths)
    cmd = ["uvx", "lizard", "-Eduplicate"]
    for lang in sorted({LIZARD_LANG[os.path.splitext(f)[1]] for f in files}):
        cmd += ["-l", lang]
    for pat in DEFAULT_EXCLUDE:
        cmd += ["-x", pat.replace("**/", "*/")]
    r = subprocess.run(cmd + targets, capture_output=True, text=True)
    if r.returncode and not r.stdout.strip():
        tail = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"exit {r.returncode}"
        die(f"lizard on {' '.join(targets)}: {tail}")
    return parse_lizard(r.stdout)


def parse_lizard(text):
    """Return (functions, clone_groups): functions as (file, name, start, end,
    cc, nloc); clone_groups as lists of (file, start, end)."""
    funcs, groups, cur = {}, [], None
    for line in text.splitlines():
        m = LIZ_FUNC.match(line)
        if m:  # over-threshold functions are listed again in a warnings section
            nloc, cc, name, start, end, path = m.groups()
            key = (os.path.normpath(path), int(start))
            funcs[key] = (key[0], name, key[1], int(end), int(cc), int(nloc))
            continue
        if line.startswith("Duplicate block:"):
            cur = []
            groups.append(cur)
            continue
        m = LIZ_DUP.match(line)
        if m and cur is not None:
            cur.append((os.path.normpath(m.group(1)), int(m.group(2)), int(m.group(3))))
    return list(funcs.values()), [g for g in groups if g]


def lizard_metrics(files, base):
    with Materialized(files, base) as tmp:
        funcs, groups = lizard(tmp, files)
    if not funcs:
        return {}
    mass = [(cc, cc * math.sqrt(nloc)) for _, _, _, _, cc, nloc in funcs]
    total = sum(m for _, m in mass)
    clone_lines = {(f, i) for g in groups for f, a, b in g for i in range(a, b + 1)}
    total_loc = sum(nloc for *_, nloc in funcs)
    return {
        "files_scanned": len({f for f, *_ in funcs}),
        "total_loc": total_loc,
        "high_cc_functions": sum(1 for cc, _ in mass if cc > CC_THRESHOLD),
        "clone_loc": len(clone_lines),
        "verbosity_flagged_loc": len(clone_lines),
        "erosion": sum(m for cc, m in mass if cc > CC_THRESHOLD) / total if total else 0,
        "verbosity": len(clone_lines) / total_loc if total_loc else 0,
    }


def lizard_findings(files, scope):
    funcs, groups = lizard(scope, files)
    out = []
    for path, name, start, end, cc, nloc in funcs:
        if cc > CC_THRESHOLD:
            out.append(("erosion", None, f"function `{name}` exceeds complexity threshold",
                        [(path, start, end)], f"complexity: {cc}, sloc: {nloc}"))
    for g in groups:
        n = g[0][2] - g[0][1] + 1
        out.append(("duplicate-structure", None,
                    f"duplicated block ({n} lines, {len(g)} instances)",
                    list(g), ""))
    return out


# --- shared ------------------------------------------------------------------

class Materialized:
    """Temp dir holding `files` from `base` (git archive) or the working tree."""

    def __init__(self, files, base):
        self.files, self.base = files, base

    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix="slop-")
        if self.base is not None:
            existing = git("ls-tree", "-r", "-z", "--name-only", self.base, "--", *self.files).split("\0")[:-1]
            if existing:
                tar = subprocess.run(["git", "archive", self.base, "--", *existing],
                                     capture_output=True)
                subprocess.run(["tar", "-x", "-C", self.tmp], input=tar.stdout, check=True)
            return self.tmp
        for f in self.files:
            try:
                os.makedirs(os.path.dirname(os.path.join(self.tmp, f)) or self.tmp, exist_ok=True)
                shutil.copy(f, os.path.join(self.tmp, f))
            except FileNotFoundError:
                continue  # deleted in the working tree
        return self.tmp

    def __exit__(self, *exc):
        shutil.rmtree(self.tmp, ignore_errors=True)


def touched_ranges(base):
    """{path: [(start, end), ...]} of head-side line ranges the diff touches."""
    out = {}
    path = None
    for line in git("diff", "--no-prefix", "-U0", base, "--", ".").splitlines():
        if line.startswith("+++ "):
            path = None if line == "+++ /dev/null" else line[4:].rstrip("\t")
        elif line.startswith("@@") and path:
            hunk = line.split("+", 1)[1].split()[0]
            start, _, n = hunk.partition(",")
            start, n = int(start), int(n) if n else 1
            out.setdefault(path, []).append((start, max(start, start + n - 1)))
    for path in git("ls-files", "-z", "--others", "--exclude-standard").split("\0"):
        if path:
            out[path] = [(1, 1 << 30)]
    return out


def span(kind, msg, metric, line, end=None):
    """Head-side line range a finding covers, for overlap with the diff. Without
    a reported end, estimate from the size in the message; sloc undercounts a
    function with comments or blank lines."""
    if end is not None:
        return line, end
    if kind in ("erosion", "cog_erosion"):
        m = re.search(r"sloc: (\d+)", metric)
    else:
        m = re.search(r"\((\d+) lines", msg)
    n = int(m.group(1)) if m else 1
    return line, line + n - 1


def overlaps(a, ranges):
    return any(s <= a[1] and a[0] <= e for s, e in ranges)


def parse_int(raw, flag):
    if raw is None:
        die(f"{flag} needs an integer")
    try:
        return int(raw)
    except ValueError:
        die(f"{flag} needs an integer, got {raw!r}")


def parse_args(argv):
    base, scope, show_all, budget = "HEAD", None, False, None
    args = iter(argv)
    for a in args:
        if a == "--scope":
            scope = next(args, None) or die("--scope needs a DIR")
        elif a.startswith("--scope="):
            scope = a.split("=", 1)[1] or die("--scope needs a DIR")
        elif a == "--budget":
            budget = parse_int(next(args, None), "--budget")
        elif a.startswith("--budget="):
            budget = parse_int(a.split("=", 1)[1], "--budget")
        elif a == "--all":
            show_all = True
        elif a.startswith("-"):
            die(f"unknown flag {a}")
        else:
            base = a
    return base, scope, show_all, budget


def _existing_dir(path):
    d = os.path.dirname(os.path.normpath(path))
    while d and d != "." and not os.path.isdir(d):
        d = os.path.dirname(d)
    return d or "."


def auto_scope(files):
    """Smallest set of existing directories covering `files` for neighbor-clone scanning."""
    dirs = {_existing_dir(f) for f in files}
    if not dirs or "." in dirs:
        return ["."]
    out = []
    for d in sorted(dirs):
        if not any(d.startswith(p + os.sep) for p in out):
            out.append(d)
    return out


def format_hits(findings, ranges, show_all):
    """(lines to print, count hidden). A finding is kept if any of its
    locations overlaps a touched range; the anchor is the touched one."""
    hits, skipped = [], 0
    for kind, rule, msg, locs, metric in findings:
        in_diff = [(p, l) for p, l, e in locs
                   if p in ranges and overlaps(span(kind, msg, metric, l, e), ranges[p])]
        locs = [(p, l) for p, l, _ in locs]
        if not in_diff and not show_all:
            skipped += 1
            continue
        anchor = in_diff[0] if in_diff else locs[0]
        others = [f"{p}:{l}" for p, l in locs if (p, l) != anchor]
        tag = f"{kind}[{rule}]" if rule else kind
        parts = [f"  {anchor[0]}:{anchor[1]} {tag}: {msg}"]
        if metric:
            parts.append(f"[{metric}]")
        if others:
            parts.append("also at " + ", ".join(others[:3]))
        hits.append(" ".join(parts))
    return hits, skipped


def _record_delta(buckets, prod_files, path, added, deleted):
    norm = os.path.normpath(path)
    bucket = file_bucket(norm)
    buckets[bucket][0] += added
    buckets[bucket][1] += deleted
    if bucket == "prod":
        pa, pd = prod_files.get(norm, (0, 0))
        prod_files[norm] = (pa + added, pd + deleted)


def line_delta(base, ranges):
    buckets = {"prod": [0, 0], "tests": [0, 0], "docs": [0, 0]}
    prod_files = {}
    for entry in git("diff", "--numstat", "-z", "--no-renames", base, "--", ".").split("\0"):
        parts = entry.split("\t", 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            _record_delta(buckets, prod_files, parts[2], int(parts[0]), int(parts[1]))
    for f, r in ranges.items():
        if r == [(1, 1 << 30)]:  # untracked: numstat does not see it
            try:
                with open(f, "rb") as fh:
                    _record_delta(buckets, prod_files, f, sum(1 for _ in fh), 0)
            except OSError:
                pass
    return buckets, prod_files


def print_metrics(label, b, h):
    if not h.get("files_scanned"):
        return
    print(f"changed files ({label}), base -> head:")
    for name, key in (("functions CC>10", "high_cc_functions"),
                      ("clone loc", "clone_loc"),
                      ("flagged loc", "verbosity_flagged_loc"),
                      ("total loc", "total_loc")):
        print(f"  {name}: {b.get(key, 0)} -> {h.get(key, 0)}")
    print(f"  erosion: {b.get('erosion', 0):.2f} -> {h['erosion']:.2f}"
          f"   verbosity: {b.get('verbosity', 0):.2f} -> {h['verbosity']:.2f}")


def collect_metrics(label, subset, metrics, base):
    prod = [f for f in subset if not is_test(f)]
    tests = [f for f in subset if is_test(f)]
    groups = [(f"{label}, {t}", g) for t, g in (("prod", prod), ("tests", tests)) if g]
    if len(groups) == 1 and prod:
        groups = [(label, prod)]
    rows, prod_clone = [], None
    for tag, group in groups:
        b, h = metrics(group, base), metrics(group, None)
        rows.append((tag, b, h))
        if group is prod and h.get("files_scanned"):
            prod_clone = (b.get("clone_loc", 0), h.get("clone_loc", 0))
    return rows, prod_clone


def format_delta_line(base, nfiles, buckets):
    added = sum(v[0] for v in buckets.values())
    deleted = sum(v[1] for v in buckets.values())
    pa, pd = buckets["prod"]
    parts = [f"prod: +{pa} -{pd} ({pa - pd:+d} net)"]
    for key, label in (("tests", "tests"), ("docs", "docs/locks")):
        a, d = buckets[key]
        if a or d:
            parts.append(f"{label}: +{a} -{d}")
    return f"diff vs {base}: {nfiles} files, +{added} -{deleted} [{'; '.join(parts)}]"


def check_budget(budget, buckets, prod_files):
    if budget is None:
        return 0
    pa, pd = buckets["prod"]
    net = pa - pd
    ta, td = buckets["tests"]
    excluded = f"tests/docs/locks excluded; tests net {ta - td:+d}"
    if net <= budget:
        print(f"budget ok: prod net {net:+d} <= {budget} ({excluded})")
        return 0
    print(f"budget exceeded: prod net {net:+d} > {budget} (over by +{net - budget}; {excluded})")
    growers = sorted(
        ((a - d, a, d, p) for p, (a, d) in prod_files.items() if a - d > 0),
        reverse=True,
    )
    if growers:
        print("largest prod additions:")
        for delta, a, d, p in growers[:5]:
            print(f"  +{delta:<4d} {p} (+{a} -{d})")
    print("subtract or ask before shipping; do not raise --budget silently")
    return 3


def fork_point(base):
    """Where HEAD left BASE. A diff against BASE's tip reads every commit BASE
    gained since as this change's deletions, and those earn budget back."""
    r = subprocess.run(["git", "merge-base", base, "HEAD"], capture_output=True, text=True)
    fork = r.stdout.strip()
    if not fork or fork == git("rev-parse", base + "^{commit}").strip():
        return base
    print(f"{base} has moved since this branch left it; comparing against the fork point {fork[:10]}")
    return fork


def main(argv):
    base, scope, show_all, budget = parse_args(argv)
    root = git("rev-parse", "--show-toplevel").strip()
    os.chdir(root)
    base = fork_point(base)
    CONFIG.append(default_config(root))
    try:
        rc = run(base, scope, show_all, budget)
    finally:
        if CONFIG[0]:
            shutil.rmtree(os.path.dirname(CONFIG[0]), ignore_errors=True)
    if rc:
        sys.exit(rc)


def select_backends(files):
    scb_files = [f for f in files if os.path.splitext(f)[1] in SCB_EXT]
    liz_files = [f for f in files if os.path.splitext(f)[1] in LIZARD_LANG]
    out = []
    if scb_files:
        out.append(("scb-check", scb_files, scb_metrics, scb_findings))
    if liz_files:
        out.append(("lizard", liz_files, lizard_metrics, lizard_findings))
    return out


def run(base, scope, show_all, budget=None):
    ranges = touched_ranges(base)
    files = sorted(ranges)
    if not files:
        print(f"no changes vs {base}")
        return check_budget(budget, {"prod": [0, 0], "tests": [0, 0], "docs": [0, 0]}, {})
    buckets, prod_files = line_delta(base, ranges)
    print(format_delta_line(base, len(files), buckets))

    backends = select_backends(files)
    if not backends:
        print("changed files: none in a language either backend scans")
        return check_budget(budget, buckets, prod_files)
    if not shutil.which("uvx"):
        die("uvx not found (scb-check and lizard run via uvx)")

    jobs = []
    used_scopes = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, 2 * len(backends))) as pool:
        for label, subset, metrics, find in backends:
            scopes = [scope] if scope is not None else auto_scope(subset)
            for s in scopes:
                if s not in used_scopes:
                    used_scopes.append(s)
            m_fut = pool.submit(collect_metrics, label, subset, metrics, base)
            f_fut = pool.submit(find, subset, scopes)
            jobs.append((m_fut, f_fut))

    findings, prod_clones = [], []
    for m_fut, f_fut in jobs:
        rows, pc = m_fut.result()
        for tag, b, h in rows:
            print_metrics(tag, b, h)
        if pc is not None:
            prod_clones.append(pc)
        findings += f_fut.result()

    hits, skipped = format_hits(findings, ranges, show_all)
    scope_label = scope if scope is not None else ", ".join(used_scopes)
    print(f"findings on touched lines ({scope_label}): {len(hits)}"
          + (f", {skipped} elsewhere hidden (--all)" if skipped else ""))
    for line in hits:
        print(line)
    print("leads only: a finding must name the tangle or divergence, not the number")

    clone_b = sum(b for b, _ in prod_clones)
    clone_h = sum(h for _, h in prod_clones)
    if clone_h > clone_b:
        print(f"clone growth (prod): +{clone_h - clone_b} lines ({clone_b} -> {clone_h})"
              " -- reuse existing code or delete the duplicate")
    return check_budget(budget, buckets, prod_files)


if __name__ == "__main__":
    main(sys.argv[1:])
